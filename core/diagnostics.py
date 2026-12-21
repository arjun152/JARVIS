"""Environment checks and a tiny LLM connectivity test (standard library only)."""
import ctypes
import json
import os
import platform
import sys
import urllib.error
import urllib.request

from core import paths, secrets

_ENDPOINTS = {
    "groq": "https://api.groq.com/openai/v1/models",
}


def process_memory_mb() -> float | None:
    """Working-set memory of this process in MB (Windows only, no extra packages)."""
    if os.name != "nt":
        return None

    class Counters(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]

    counters = Counters()
    counters.cb = ctypes.sizeof(Counters)
    handle = ctypes.windll.kernel32.GetCurrentProcess()
    if ctypes.windll.psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
        return counters.WorkingSetSize / (1024 * 1024)
    return None


def report(config: dict) -> list[tuple[str, bool, str]]:
    """Return (check name, passed, detail) rows."""
    provider = config["ai"]["provider"]
    mem = process_memory_mb()
    rows = [
        ("Python 3.11+", sys.version_info >= (3, 11), platform.python_version()),
        ("Operating system", True, f"{platform.system()} {platform.release()}"),
        ("Data folder writable", os.access(paths.app_dir(), os.W_OK), str(paths.app_dir())),
        ("Config file", paths.config_file().exists(), str(paths.config_file())),
        (f"API key stored ({provider})", secrets.get_key(provider) is not None,
         "found in Credential Manager" if secrets.get_key(provider) else
         f"missing. Run: run.bat --set-key {provider}"),
    ]
    if mem is not None:
        rows.append(("Memory use of JARVIS", mem < 300, f"{mem:.0f} MB (target: under 300 MB)"))
    return rows


def check_llm(config: dict) -> tuple[bool, str]:
    """Verify the stored key works by listing models. Sends no user data."""
    provider = config["ai"]["provider"]
    url = _ENDPOINTS.get(provider)
    if url is None:
        return False, f"Connectivity test for '{provider}' is not implemented yet."
    key = secrets.get_key(provider)
    if not key:
        return False, f"No API key stored. Run: run.bat --set-key {provider}"
    shape = f"length {len(key)}, starts with '{key[:4]}'"
    if not key.startswith("gsk_") or any(c.isspace() for c in key):
        return False, (f"Stored key looks malformed ({shape}). Groq keys start with "
                       f"'gsk_' and contain no spaces. Re-run --set-key and paste only the key.")
    request = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {key}",
        "User-Agent": "JARVIS/0.1",
        "Accept": "application/json",
    })
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")[:300]
        if exc.code in (401, 403):
            return False, f"The provider rejected the key ({shape}). Re-enter it with --set-key."
        return False, f"HTTP {exc.code} (key {shape}). Server said: {body}"
    except (urllib.error.URLError, TimeoutError):
        return False, "Could not reach the provider. Check your internet connection."
    ids = {m.get("id") for m in data.get("data", [])}
    wanted = config["ai"]["model"]
    if wanted in ids:
        return True, f"Key works. Model '{wanted}' is available."
    return True, (f"Key works, but model '{wanted}' was not listed. "
                  f"Edit ai.model in {paths.config_file()}. Some available: {sorted(i for i in ids if i)[:5]}")