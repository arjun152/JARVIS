"""Chat client for Groq's OpenAI-compatible API (standard library only), with retries, a list of
spare models, and backup providers (Gemini, a local Ollama model, anything OpenAI-compatible) that
take over when the main one is down, rate-limited or has retired the model. Everything about which
model and provider to use comes from config.json, never from this file."""
import copy
import json
import logging
import time
import socket
import urllib.error
import urllib.parse
import urllib.request

from core import providers
from core import secrets

log = logging.getLogger(__name__)
URL = "https://api.groq.com/openai/v1/chat/completions"


class LLMError(RuntimeError):
    """The model could not be reached or answered badly; the message is safe to show."""

    def __init__(self, message: str, code: int | None = None, body: str = ""):
        super().__init__(message)
        self.code, self.body = code, body
        self.retry_after: float | None = None


def _model_gone(exc: "LLMError") -> bool:
    """The provider says this model name is retired or unknown (not a key or rate-limit problem)."""
    if exc.code not in (400, 404):
        return False
    body = (exc.body or "").lower()
    if "tool_use_failed" in body:
        return False
    return exc.code == 404 or any(w in body for w in ("decommission", "not found", "does not exist", "no longer supported", "deprecated"))


def _should_fall_back(exc: "LLMError") -> bool:
    """Problems another provider could fix: network, keys, limits, outages, a retired model."""
    if exc.code == 400 and ("api key" in exc.body.lower() or "api_key" in exc.body.lower()):
        return True                                    # Gemini reports a bad key as 400
    if exc.code is None or exc.code in (401, 402, 403, 404, 408, 413, 429):
        return True
    return exc.code >= 500 or _model_gone(exc)


class GroqClient:
    def __init__(
        self,
        model: str,
        api_key: str | None = None,
        opener=None,
        sleep=time.sleep,
        timeout: float = 20,
        retries: int = 2,
        max_completion_tokens: int = 1200,
        max_retry_wait: float = 5.0,
        url: str = URL,
        provider: str = "groq",
        key_name: str | None = "groq",
        fallback_models: list[str] | None = None,
        backups: list["GroqClient"] | None = None,
        cooldown: float = 60.0,
        effort: str | None = None,
    ):
        self.effort = effort                 # default reasoning effort for models that support it
        self.url, self.provider, self.key_name = url, provider, key_name
        self.fallback_models = list(fallback_models or [])
        self.backups = list(backups or [])
        self.cooldown = cooldown
        self._down: dict = {}                # (address, key) -> time until which it is tried last
        self.last_used = provider            # which provider answered last (shown in logs / status)
        self.model = model
        self._key = api_key
        self.opener = opener or urllib.request.urlopen
        self.sleep = sleep
        self.timeout = timeout
        self.retries = retries
        self.max_completion_tokens = max_completion_tokens
        self.max_retry_wait = max_retry_wait
        # key_secret -> {"status": "ready"|"limited"|"invalid"|"error", "detail": str, "updated_at": float}
        self._key_status: dict[str, dict] = {}

    def _current_key_value(self) -> str | None:
        if self._key:
            return self._key
        return secrets.get_key(self.key_name) if self.key_name else None

    def _record_status(self, key_val: str | None, status: str, detail: str) -> None:
        if not key_val:
            return
        self._key_status[key_val] = {
            "status": status,
            "detail": detail,
            "updated_at": time.monotonic(),
        }

    def get_key_status(self, key_val: str | None = None) -> dict:
        target = key_val if key_val is not None else self._current_key_value()
        if not target:
            return {"status": "missing", "detail": "No key", "updated_at": 0.0}
        return dict(
            self._key_status.get(target)
            or {
                "status": "ready",
                "detail": "No limit hit",
                "updated_at": 0.0,
            }
        )

    def _api_key(self) -> str:
        key = self._current_key_value()
        if not key:
            raise LLMError(f"No {self.provider} key is stored. Add one in Settings or run: run.bat --set-key {self.key_name}")
        return key

    # ----- public entry point: spare models, then backup providers -----
    def chat(self, messages: list[dict], tools: list[dict] | None = None,
             max_tokens: int | None = None, effort: str | None = None,
             model: str | None = None, extra: dict | None = None) -> dict:
        """Send a conversation; returns the assistant message dict (content and/or tool_calls).
        A call that names its own model (screen vision) stays on this provider."""
        chain = [self] if model else [self] + [b for b in self.backups
                                             if b.opener is not urllib.request.urlopen or _listening(b.url)]
        candidates = [c for client in chain for c in self._every_key(client)]
        now = time.monotonic()
        ready = sorted(candidates, key=lambda c: self._down.get(_slot_id(c), 0) > now)   # paused ones go last, never dropped
        long_job = (max_tokens or 0) > 1000
        failed: list[tuple[str, LLMError]] = []
        unreachable: set[str] = set()                  # servers that are down: their other keys would fail too
        for i, client in enumerate(ready):
            if client.url in unreachable:
                continue
            if i < len(ready) - 1:                     # something else can take over: don't wait or retry
                client.retries = 1
                if not long_job and not _local(client.url):
                    client.timeout = min(client.timeout, QUICK_TIMEOUT)
            before = client.model
            key_id = _slot_id(client)
            try:
                message = client._chat_with_spares(messages, tools, max_tokens, effort, model, extra)
                self._down.pop(key_id, None)
                if client.provider != self.last_used:
                    log.warning("Now using %s (%s)", client.provider, client.model)
                self.last_used = client.provider
                self.last_model = getattr(client, "used_model", client.model)
                if client.model != before and client.key_name == self.key_name:
                    self.model = client.model          # remember a retired model's replacement
                return message
            except LLMError as exc:
                failed.append((client.provider, exc))
                if not _should_fall_back(exc):
                    if len(failed) == 1:
                        raise
                    break
                network = exc.code is None and bool(client._current_key_value() or not client.key_name)
                if network or (exc.code or 0) >= 500:
                    unreachable.add(client.url)
                if exc.code == 429:
                    pause = exc.retry_after or self.cooldown
                elif exc.code is None or exc.code >= 500 or exc.code == 408:
                    pause = 10.0
                else:
                    pause = 600.0                      # bad or used-up key
                self._down[key_id] = time.monotonic() + pause
                log.warning("%s failed (%s); trying the next one", client.key_name or client.provider, exc)
        if len(failed) == 1:
            raise failed[0][1]
        # one line per provider, so ten bad keys don't become a wall of text
        first: dict[str, LLMError] = {}
        for name, err in failed:
            first.setdefault(name, err)
        summary = " | ".join(f"{name}: {str(err)[:150]}" for name, err in first.items())
        lead = failed[0][1]
        raise LLMError(f"No AI provider answered. {summary}", lead.code, lead.body)

    def _every_key(self, client: "GroqClient") -> list["GroqClient"]:
        """One copy of `client` for each key stored for its provider, the chosen key first."""
        spare = copy.copy(client)
        spare.backups = []
        if _local(client.url) and client.opener is urllib.request.urlopen:
            spare.model = _installed_model(client.url, client.model)
        if client._key or not client.key_name or client.key_name.split("~")[0] != client.provider:
            return [spare]
        names = [secrets.key_name(client.provider, n) for n in secrets.slots_with_keys(client.provider)]
        if not names:
            return [spare]
        names.sort(key=lambda n: n != client.key_name)
        out = []
        for name in names:
            one = copy.copy(spare)
            one.key_name = name
            out.append(one)
        return out

    def _chat_with_spares(self, messages, tools, max_tokens, effort, model, extra) -> dict:
        """Try this provider's model, then its spare models if the model has been retired."""
        models = [model or self.model] + ([] if model else [m for m in self.fallback_models if m != self.model])
        limited = False
        for i, name in enumerate(models):
            try:
                message = self._request(messages, tools, max_tokens, effort, name, extra)
                if i and not model and not limited:
                    log.warning("Model %s is gone; switched to %s", models[0], name)
                    self.model = name
                self.used_model = name
                return message
            except LLMError as exc:
                # each model has its own free limit, so a busy one can be covered by the next
                if i == len(models) - 1 or not (_model_gone(exc) or exc.code == 429):
                    raise
                limited = limited or exc.code == 429
        raise LLMError("No model answered.")

    def _request(self, messages: list[dict], tools: list[dict] | None,
                 max_tokens: int | None, effort: str | None, model: str, extra: dict | None) -> dict:
        trimmed_messages = self._trim_messages(messages, keep_recent=12)
        wanted = max_tokens or self.max_completion_tokens
        payload = {
            "model": model,
            "messages": self._prepare(trimmed_messages),
            "temperature": 0.2,
        }
        if self.provider == "groq":
            payload["max_completion_tokens"] = wanted
        else:                                 # other providers count hidden "thinking" tokens too: leave room
            payload["max_tokens"] = max(wanted, 2048)
        if extra and self.provider == "groq":
            payload.update(extra)
        effort = effort or self.effort
        if effort and "gpt-oss" in model:
            payload["reasoning_effort"] = effort
        if tools:
            payload["tools"] = tools
            payload.setdefault("tool_choice", "auto")
        data = json.dumps(payload).encode("utf-8")
        last = "unknown problem"
        used_key: str | None = None

        for attempt in range(1, self.retries + 1):
            used_key = self._api_key() if self.key_name else None
            headers = {"Content-Type": "application/json", "User-Agent": "JARVIS/0.7", "Accept": "application/json"}
            if used_key:
                headers["Authorization"] = f"Bearer {used_key}"
            request = urllib.request.Request(self.url, data=data, method="POST", headers=headers)
            try:
                with self.opener(request, timeout=self.timeout) as response:
                    body = json.loads(response.read().decode("utf-8"))
                self._record_status(used_key, "ready", "OK")
                choice = body["choices"][0]
                if choice.get("finish_reason") == "length" and wanted < 2400:     # cut off: ask again with more room
                    return self._request(messages, tools, wanted * 2, effort, model, extra)
                return self._fix_reply(choice["message"])
            except urllib.error.HTTPError as exc:
                text = exc.read().decode("utf-8", "replace")[:600]
                if exc.code in (401, 403):
                    msg = f"{self.provider.title()} rejected the API key. Switch or update it in Settings."
                    self._record_status(used_key, "invalid", f"HTTP {exc.code}")
                    raise LLMError(msg, exc.code, text)
                if exc.code == 429:
                    retry_after = exc.headers.get("Retry-After") if exc.headers else None
                    rem_tokens = exc.headers.get("x-ratelimit-remaining-tokens") if exc.headers else None
                    rem_reqs = exc.headers.get("x-ratelimit-remaining-requests") if exc.headers else None
                    parts = ["429 Limit Hit"]
                    if retry_after:
                        parts.append(f"retry {retry_after}s")
                    if rem_tokens is not None:
                        parts.append(f"tok_left={rem_tokens}")
                    if rem_reqs is not None:
                        parts.append(f"req_left={rem_reqs}")
                    self._record_status(used_key, "limited", " · ".join(parts))

                if exc.code in (429, 500, 502, 503, 504) and attempt < self.retries and not (exc.code == 429 and self.backups):
                    header_wait = 0.0
                    if exc.headers and exc.headers.get("Retry-After"):
                        try:
                            header_wait = float(exc.headers.get("Retry-After"))
                        except ValueError:
                            header_wait = 0.0
                    raw_wait = header_wait if header_wait > 0 else (1.2 * attempt)
                    wait = min(raw_wait, self.max_retry_wait)
                    last = f"HTTP {exc.code}"
                    log.warning("%s %s, retrying in %.1fs", self.provider, exc.code, wait)
                    self.sleep(wait)
                    continue
                if exc.code == 429:
                    limit = LLMError(
                        f"{self.provider.title()} rate limit hit (429). Switch key in Settings or wait a few seconds.",
                        429,
                        text,
                    )
                    try:
                        limit.retry_after = float(exc.headers.get("Retry-After")) if exc.headers else None
                    except (TypeError, ValueError):
                        pass
                    raise limit
                self._record_status(used_key, "error", f"HTTP {exc.code}")
                raise LLMError(f"{self.provider.title()} returned HTTP {exc.code}: {text[:300]}", exc.code, text)
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                last = str(exc)
                self._record_status(used_key, "error", f"Network: {last[:36]}")
                if attempt < self.retries:
                    self.sleep(min(1.2 * attempt, self.max_retry_wait))
                    continue
            except (KeyError, IndexError, ValueError) as exc:
                self._record_status(used_key, "error", f"Bad reply: {type(exc).__name__}")
                raise LLMError(f"{self.provider.title()} sent a reply I could not read ({type(exc).__name__}).") from exc
        raise LLMError(f"Could not reach {self.provider.title()} after {self.retries} tries ({last}). Check your internet connection.")

    def _prepare(self, messages: list[dict]) -> list[dict]:
        """Adapt the shared conversation to this provider without changing the original."""
        gemini = "generativelanguage.googleapis.com" in self.url
        out = []
        for m in messages:
            calls = m.get("tool_calls")
            if not calls:
                out.append(m)
                continue
            fixed = []
            for c in calls:
                c = dict(c)
                if gemini and not c.get("extra_content"):     # calls made by another model carry no signature
                    c["extra_content"] = {"google": {"thought_signature": "skip_thought_signature_validator"}}
                elif not gemini:
                    c.pop("extra_content", None)
                fixed.append(c)
            out.append({**m, "tool_calls": fixed})
        return out

    @staticmethod
    def _fix_reply(message: dict) -> dict:
        for n, call in enumerate(message.get("tool_calls") or []):
            if not call.get("id"):                             # some providers omit ids
                call["id"] = f"call_{n}_{int(time.time() * 1000) % 100000}"
        return message

    @staticmethod
    def _trim_messages(messages: list[dict], keep_recent: int = 12) -> list[dict]:
        if len(messages) <= keep_recent + 1:
            return messages
        system_msgs = [m for m in messages if m.get("role") == "system"][:1]
        non_system = [m for m in messages if m.get("role") != "system"]
        start = max(0, len(non_system) - keep_recent)
        while start > 0 and non_system[start].get("role") == "tool":
            start -= 1                    # a tool result must follow the request that made it
        kept = non_system[start:]
        if not any(m.get("role") == "user" for m in kept):
            asked = next((m for m in reversed(non_system[:start]) if m.get("role") == "user"), None)
            if asked:
                kept = [asked] + kept     # long tasks must not forget what was asked
        return system_msgs + kept


QUICK_TIMEOUT = 10.0          # seconds one key gets to answer while another is still waiting its turn


def _local(url: str) -> bool:
    return urllib.parse.urlparse(url).hostname in ("localhost", "127.0.0.1")


def _slot_id(client: "GroqClient") -> tuple:
    return client.url, client._current_key_value() or client.provider


def _installed_model(url: str, wanted: str) -> str:
    """The configured Ollama model if it is installed, otherwise any installed one (llama, mistral ...)."""
    parts = urllib.parse.urlparse(url)
    try:
        with urllib.request.urlopen(f"{parts.scheme}://{parts.netloc}/api/tags", timeout=0.5) as response:
            names = [m["name"] for m in json.loads(response.read().decode("utf-8"))["models"]]
    except (OSError, ValueError, KeyError, TypeError):
        return wanted
    names = [n for n in names if "embed" not in n]
    return wanted if wanted in names or not names else names[0]


def _listening(url: str) -> bool:
    """False for a model on this PC (e.g. Ollama) that is not running, so it never hides the real error."""
    parts = urllib.parse.urlparse(url)
    if parts.hostname not in ("localhost", "127.0.0.1"):
        return True
    try:
        with socket.create_connection((parts.hostname, parts.port or 80), timeout=0.2):
            return True
    except OSError:
        return False


ChatClient = GroqClient


GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
GEMINI_MODEL = "gemini-3.8-flash"
PROVIDERS = ("groq", "gemini")            # the services that have a stored API key


def _backup_entry(ai: dict, name: str) -> dict | None:
    for entry in ai.get("backups", []):
        if isinstance(entry, dict) and entry.get("name") == name:
            return entry
    return None


def provider_model(cfg: dict, name: str) -> str:
    """The model name currently set for one provider."""
    ai = cfg["ai"]
    custom = providers.entry(cfg, name)
    if custom is not None:
        return custom["model"]
    if name == "groq":
        return ai["model"]
    entry = _backup_entry(ai, "gemini") or {}
    return str(entry.get("model") or GEMINI_MODEL)


def set_provider_model(cfg: dict, name: str, model: str) -> None:
    ai = cfg["ai"]
    custom = providers.entry(cfg, name)
    if custom is not None:
        custom["model"] = model
        return
    if name == "groq":
        ai["model"] = model
        return
    entry = _backup_entry(ai, "gemini")
    if entry is None:
        entry = {"name": "gemini", "enabled": True, "key": "gemini", "model": model, "timeout": 30, "url": GEMINI_URL}
        ai.setdefault("backups", []).append(entry)
    entry["model"] = model


def _key_for(entry_name: str, configured: str | None) -> str | None:
    """Providers with stored keys use whichever key slot is active; anything else keeps its configured key name."""
    if entry_name in PROVIDERS or configured == entry_name:
        return secrets.active_name(entry_name)
    return configured or None


def _backup_client(entry: dict) -> "GroqClient":
    name = str(entry.get("name", "backup"))
    return GroqClient(entry["model"], url=entry["url"], provider=name,
                      key_name=_key_for(name, entry.get("key")), timeout=float(entry.get("timeout", 30)), retries=1)


def build_client(cfg: dict, retries: int = 5) -> GroqClient:
    """Make the main client from config.json, with its spare models and backup providers.
    ai.provider picks the main one (groq or gemini); the other one becomes a backup."""
    ai = cfg["ai"]
    secrets.use_slots(ai.get("key_slots"))
    main_name = ai.get("provider", "groq")
    extra = []
    if secrets.get_key("openrouter") and "openrouter" not in providers.custom(cfg):                  # optional third free service
        extra.append({"name": "openrouter", "enabled": True, "key": "openrouter", "model": "openrouter/free",
                      "timeout": 20, "url": "https://openrouter.ai/api/v1/chat/completions"})
    cooldown = float(ai.get("backup_cooldown_seconds", 60))
    backups = []
    for entry in extra + ai.get("backups", []):
        if not isinstance(entry, dict) or not entry.get("enabled", True) or not entry.get("url") or not entry.get("model"):
            continue
        if main_name != "groq" and entry.get("name") == main_name:
            continue                                   # it is the main client now
        backups.append(_backup_client(entry))
    for name, spec in providers.custom(cfg).items():     # every service you added also takes over
        if name != main_name and all(b.provider != name for b in backups):
            backups.append(_backup_client({"name": name, "key": name, **spec}))
    backups.sort(key=lambda b: _local(b.url))            # the model on this PC is the last resort
    custom = providers.entry(cfg, main_name)
    if custom is not None:                             # a service you added by name is the main AI
        groq = GroqClient(ai["model"], fallback_models=ai.get("fallback_models", []), retries=1,
                          key_name=secrets.active_name("groq"), effort=ai.get("reasoning_effort"))
        return GroqClient(custom["model"], url=custom["url"], provider=main_name,
                          key_name=secrets.active_name(main_name), timeout=float(custom.get("timeout", 30)),
                          retries=min(retries, 2), backups=[groq] + backups, cooldown=cooldown)
    if main_name == "gemini":
        entry = _backup_entry(ai, "gemini") or {}
        groq = GroqClient(ai["model"], fallback_models=ai.get("fallback_models", []), retries=1,
                          key_name=secrets.active_name("groq"), effort=ai.get("reasoning_effort"))
        return GroqClient(provider_model(cfg, "gemini"), url=entry.get("url") or GEMINI_URL, provider="gemini",
                          key_name=secrets.active_name("gemini"), timeout=float(entry.get("timeout", 30)),
                          retries=min(retries, 2), backups=[groq] + backups, cooldown=cooldown)
    return GroqClient(ai["model"], retries=min(retries, 2) if backups else retries,
                      key_name=secrets.active_name("groq"), fallback_models=ai.get("fallback_models", []), backups=backups, cooldown=cooldown,
                      effort=ai.get("reasoning_effort"))


def switch_client(client: GroqClient, cfg: dict) -> None:
    """Re-point a running client at the provider/model now in cfg, in place, so everything that
    already holds the client (agent, vision, drawing) switches at once."""
    fresh = build_client(cfg, retries=client.retries if client.provider == "groq" else 5)
    for field in ("url", "provider", "key_name", "model", "fallback_models", "backups", "cooldown",
                  "timeout", "retries", "last_used", "effort"):
        setattr(client, field, getattr(fresh, field))
    client._key = None
    client._down.clear()
