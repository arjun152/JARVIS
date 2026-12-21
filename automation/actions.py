"""The action registry. Every capability is a named tool with typed parameters, a risk level
and honest results, but the tools themselves now live in the skills/ folder, one file per
skill, and register themselves. This file only assembles them and runs them safely.

To add a capability, add a file to skills/ (see skills/power_skill.py); nothing here changes."""
import logging
from typing import Any

import skills
from automation import clipboard, files, input_control, screen, system_controls, windows
from browser.web import BrowserError
from core import history, stop
from skills.base import Context, Param, RISKS, Tool, ToolResult      # noqa: F401  (re-exported for callers)
from skills.browser_skill import BROWSER_TOOLS                       # noqa: F401
from skills.input_skill import SHELL_EXES, SHELL_TITLE_WORDS, key_block_reason, typing_block_reason  # noqa: F401

log = logging.getLogger(__name__)
registry_extras: dict = {}

# Tools whose results contain what the user typed or copied: history keeps only a generic line for them.
_PRIVATE = {"type", "key", "setclipboard", "webfill", "newfile", "whatsappdraft", "whatsappsend"}


class ToolArgError(ValueError):
    pass


def bind_cli(tool: Tool, args: list[str], flags: dict[str, str] | None = None) -> dict[str, Any]:
    """Turn command-line words into typed keyword arguments for a tool."""
    flags = flags or {}
    positional = [p for p in tool.params if not p.flag_only]
    kwargs: dict[str, Any] = {}
    remaining = list(args)
    for p in positional:
        if p.rest:
            if remaining:
                kwargs[p.name] = " ".join(remaining)
                remaining = []
            continue
        if remaining:
            raw = remaining.pop(0)
            try:
                kwargs[p.name] = p.type(raw)
            except ValueError:
                raise ToolArgError(f"'{raw}' is not a valid {p.type.__name__} for <{p.name}>. Usage: {tool.usage()}")
    if remaining:
        raise ToolArgError(f"Too many arguments. Usage: {tool.usage()}")
    for p in tool.params:
        if p.flag_only and p.name in flags:
            kwargs[p.name] = flags[p.name]
        if p.name not in kwargs:
            if p.required:
                raise ToolArgError(f"Missing <{p.name}>. Usage: {tool.usage()}")
            if p.default is not None:
                kwargs[p.name] = p.default
    return kwargs


def build_registry(cfg: dict) -> dict[str, Tool]:
    """Collect the tools from every skill file in skills/."""
    registry: dict[str, Tool] = {}
    ctx = Context(cfg=cfg, registry=registry, extras=registry_extras, files=files.FileSpace())
    registry.update(skills.build(ctx))
    return registry


def execute(tool: Tool, **kwargs) -> ToolResult:
    """Run a tool; every failure becomes a clear ToolResult instead of a crash."""
    try:
        stop.check()
        result = tool.fn(**kwargs)
        if result.ok and tool.log and not history.is_suppressed():
            first_line = result.message.strip().splitlines()[0] if result.message.strip() else tool.name
            summary = tool.description if tool.name in _PRIVATE else first_line[:200]
            history.default().record(tool.name, summary, result.undo)
        return result
    except stop.Stopped:
        return ToolResult(False, "Stopped by the emergency stop.")
    except (input_control.InputError, windows.WindowsOnlyError, files.FileError,
            clipboard.ClipboardError, screen.ScreenError, BrowserError, system_controls.ControlError) as exc:
        return ToolResult(False, str(exc))
    except Exception as exc:
        log.exception("Tool %s crashed", tool.name)
        return ToolResult(False, f"Unexpected error in '{tool.name}': {type(exc).__name__}: {exc}")


def shutdown() -> None:
    """Close anything long-lived (the browser) when JARVIS exits."""
    web = registry_extras.get("web")
    if web is not None and web.running:
        web.close()
