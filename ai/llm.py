"""Chat client for Groq's OpenAI-compatible API (standard library only), with retries, a list of
spare models, and backup providers (Gemini, a local Ollama model, anything OpenAI-compatible) that
take over when the main one is down, rate-limited or has retired the model. Everything about which
model and provider to use comes from config.json, never from this file."""
import json
import logging
import time
import urllib.error
import urllib.request

from core import secrets

log = logging.getLogger(__name__)
URL = "https://api.groq.com/openai/v1/chat/completions"


class LLMError(RuntimeError):
    """The model could not be reached or answered badly; the message is safe to show."""

    def __init__(self, message: str, code: int | None = None, body: str = ""):
        super().__init__(message)
        self.code, self.body = code, body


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
    if exc.code is None or exc.code in (401, 403, 404, 408, 413, 429):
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
        max_completion_tokens: int = 384,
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
        self._down_until = 0.0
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
        chain = [self] if model else [self] + self.backups
        now = time.monotonic()
        ready = [c for c in chain if c._down_until <= now] or chain
        failed: list[tuple[str, LLMError]] = []
        for i, client in enumerate(ready):
            try:
                message = client._chat_with_spares(messages, tools, max_tokens, effort, model, extra)
                if client.provider != self.last_used:
                    log.warning("Now using %s (%s)", client.provider, client.model)
                self.last_used = client.provider
                return message
            except LLMError as exc:
                failed.append((client.provider, exc))
                if i == len(ready) - 1 or not _should_fall_back(exc):
                    if len(failed) == 1:
                        raise
                    # Say what went wrong with EVERY provider, not only the last one (a refused connection
                    # to an unused local model hides the real problem with the main one).
                    summary = " | ".join(f"{name}: {str(err)[:150]}" for name, err in failed)
                    raise LLMError(f"No AI provider answered. {summary}", failed[0][1].code, failed[0][1].body) from exc
                client._down_until = time.monotonic() + (self.cooldown if exc.code in (None, 429) or (exc.code or 0) >= 500 else 600)
                log.warning("%s failed (%s); trying %s", client.provider, exc, ready[i + 1].provider)
        raise LLMError("No AI provider answered.")

    def _chat_with_spares(self, messages, tools, max_tokens, effort, model, extra) -> dict:
        """Try this provider's model, then its spare models if the model has been retired."""
        models = [model or self.model] + ([] if model else [m for m in self.fallback_models if m != self.model])
        for i, name in enumerate(models):
            try:
                message = self._request(messages, tools, max_tokens, effort, name, extra)
                if i and not model:
                    log.warning("Model %s is gone; switched to %s", models[0], name)
                    self.model = name
                return message
            except LLMError as exc:
                if i == len(models) - 1 or not _model_gone(exc):
                    raise
        raise LLMError("No model answered.")

    def _request(self, messages: list[dict], tools: list[dict] | None,
                 max_tokens: int | None, effort: str | None, model: str, extra: dict | None) -> dict:
        trimmed_messages = self._trim_messages(messages, keep_recent=6)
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
            payload["tool_choice"] = "auto"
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
                return self._fix_reply(body["choices"][0]["message"])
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

                if exc.code in (429, 500, 502, 503, 504) and attempt < self.retries:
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
                    raise LLMError(
                        f"{self.provider.title()} rate limit hit (429). Switch key in Settings or wait a few seconds.",
                        429,
                        text,
                    )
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
    def _trim_messages(messages: list[dict], keep_recent: int = 6) -> list[dict]:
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
    if name == "groq":
        return ai["model"]
    entry = _backup_entry(ai, "gemini") or {}
    return str(entry.get("model") or GEMINI_MODEL)


def set_provider_model(cfg: dict, name: str, model: str) -> None:
    ai = cfg["ai"]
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
    if entry_name in PROVIDERS:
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
    cooldown = float(ai.get("backup_cooldown_seconds", 60))
    backups = []
    for entry in ai.get("backups", []):
        if not isinstance(entry, dict) or not entry.get("enabled", True) or not entry.get("url") or not entry.get("model"):
            continue
        if main_name == "gemini" and entry.get("name") == "gemini":
            continue                                   # it is the main client now
        backups.append(_backup_client(entry))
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
    client._down_until = 0.0
