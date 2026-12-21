"""Clipboard and screenshots."""
from datetime import datetime

from automation import clipboard, files, screen
from skills.base import Param, Tool, ToolResult, register_skill


@register_skill
def setup(ctx):
    space = ctx.files
    auto = ctx.cfg["automation"]

    def t_clipboard() -> ToolResult:
        text = clipboard.get_text()
        if text is None:
            return ToolResult(True, "The clipboard is empty or holds something other than text (such as an image or files).")
        shown = text[:500] + (f"... ({len(text)} characters in total)" if len(text) > 500 else "")
        return ToolResult(True, f"Clipboard text ({len(text)} character(s)): {shown}")

    def t_setclipboard(text: str) -> ToolResult:
        clipboard.set_text(text)
        if clipboard.get_text() != text:
            return ToolResult(False, "Tried to copy the text, but the clipboard does not contain it (another program may have changed it).")
        return ToolResult(True, f"Copied {len(text)} character(s) to the clipboard.")

    def t_screenshot(name: str = "") -> ToolResult:
        configured = auto.get("screenshot_folder", "")
        folder = space.resolve(configured) if configured else space.known_folder("pictures") / "JARVIS Screenshots"
        file_name = files.check_name(name) if name else datetime.now().strftime("screenshot-%Y%m%d-%H%M%S")
        if not file_name.lower().endswith(".png"):
            file_name += ".png"
        target = folder / file_name
        if target.exists():
            return ToolResult(False, f"'{target}' already exists. JARVIS never overwrites files.")
        width, height, pixels = screen.capture_screen()
        png = screen.encode_png(width, height, pixels)
        folder.mkdir(parents=True, exist_ok=True)
        with open(target, "xb") as handle:
            handle.write(png)
        if not target.is_file() or target.stat().st_size != len(png) or target.read_bytes()[:8] != b"\x89PNG\r\n\x1a\n":
            return ToolResult(False, f"Saved '{target}' but the file is not a valid image.")
        warning = " Warning: the image is a single flat colour, so the capture may have been blocked." \
            if screen.is_uniform(pixels) else ""
        return ToolResult(True, f"Saved a {width}x{height} screenshot to {target} ({len(png) // 1024} KB). "
                                f"The mouse pointer is not included.{warning}")

    return [
        Tool("clipboard", "Show the text on the clipboard", "safe", [], t_clipboard, log=False),
        Tool("setclipboard", "Put text on the clipboard", "safe", [Param("text", rest=True)], t_setclipboard),
        Tool("screenshot", "Save a screenshot of the whole screen: [name]", "safe",
             [Param("name", required=False, default="")], t_screenshot),
    ]
