"""Automation rows for the --check report."""
from automation import apps, clipboard, files, screen, windows


def report(cfg: dict) -> list[tuple[str, bool, str]]:
    rows = []
    try:
        count = len(windows.list_windows())
        rows.append(("Window detection", count > 0, f"{count} window(s) visible"))
    except Exception as exc:
        rows.append(("Window detection", False, str(exc)))
    try:
        index = apps.AppIndex(aliases=cfg["automation"]["app_aliases"])
        rows.append(("Application discovery", len(index.names()) > 0, f"{len(index.names())} app name(s) known"))
    except Exception as exc:
        rows.append(("Application discovery", False, str(exc)))
    try:
        space = files.FileSpace()
        docs = space.known_folder("documents")
        rows.append(("Files", space.home.is_dir(), f"home {space.home}; documents {docs}"))
    except Exception as exc:
        rows.append(("Files", False, str(exc)))
    try:
        text = clipboard.get_text()
        rows.append(("Clipboard", True, "readable (" + ("holds text" if text else "empty or not text") + ")"))
    except Exception as exc:
        rows.append(("Clipboard", False, str(exc)))
    try:
        width, height, _ = screen.capture_screen()
        rows.append(("Screen capture", True, f"{width}x{height} captured (not saved)"))
    except Exception as exc:
        rows.append(("Screen capture", False, str(exc)))
    return rows
