"""Stage 4 probe: finds Chrome, lists its profiles, and (with --launch) tests that JARVIS
can drive a Chrome window. Changes nothing in your real Chrome profiles."""
import json
import os
import subprocess
import sys
from pathlib import Path

CHROME_PATHS = [
    Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Google/Chrome/Application/chrome.exe",
    Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Google/Chrome/Application/chrome.exe",
    Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
]
USER_DATA = Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/User Data"


def chrome_version() -> str:
    try:
        out = subprocess.run(["reg", "query", r"HKCU\Software\Google\Chrome\BLBeacon", "/v", "version"],
                             capture_output=True, text=True, timeout=10).stdout
        return out.split()[-1] if "version" in out else "unknown"
    except Exception as exc:
        return f"unknown ({exc})"


def list_profiles() -> list[tuple[str, str]]:
    state = USER_DATA / "Local State"
    data = json.loads(state.read_text(encoding="utf-8"))
    cache = data.get("profile", {}).get("info_cache", {})
    return sorted(((folder, info.get("name", "?")) for folder, info in cache.items()),
                  key=lambda item: (item[0] != "Default", len(item[0]), item[0]))


def main() -> int:
    exe = next((p for p in CHROME_PATHS if p.is_file()), None)
    print(f"Chrome program: {exe or 'NOT FOUND'}")
    print(f"Chrome version: {chrome_version()}")
    try:
        profiles = list_profiles()
        print(f"Chrome profiles ({len(profiles)}), in Chrome's own order:")
        for position, (folder, name) in enumerate(profiles, 1):
            print(f"  {position}. folder '{folder}'  display name '{name}'")
    except Exception as exc:
        print(f"Could not read the profile list: {type(exc).__name__}: {exc}")
    if "--launch" not in sys.argv:
        return 0
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("Playwright is not installed. Run: .venv\\Scripts\\pip install playwright")
        return 1
    profile_dir = Path(os.environ.get("APPDATA", ".")) / "Jarvis" / "chrome-profile"
    profile_dir.mkdir(parents=True, exist_ok=True)
    print(f"\nLaunching Chrome with a separate JARVIS profile at {profile_dir} ...")
    try:
        with sync_playwright() as pw:
            context = pw.chromium.launch_persistent_context(
                str(profile_dir), channel="chrome", headless=False, args=["--window-size=900,600"])
            page = context.pages[0] if context.pages else context.new_page()
            page.goto("https://example.com", timeout=45000)
            print(f"[PASS] Opened a page and read its title: {page.title()!r}")
            context.close()
    except Exception as exc:
        print(f"[FAIL] {type(exc).__name__}: {str(exc)[:600]}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
