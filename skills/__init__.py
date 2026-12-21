"""Skills: every capability JARVIS has lives in its own file here and registers itself.

To add one, drop a new `something_skill.py` in this folder (copy any small one, such as
power_skill.py). It is discovered automatically; no other file needs to change.
"""
import importlib
import logging
import pkgutil

from skills.base import Context, Param, Tool, ToolResult, RISKS, match_phrase, register_phrase, register_skill, setups

log = logging.getLogger(__name__)
_loaded = False


def discover() -> None:
    """Import every *_skill module once so each registers itself."""
    global _loaded
    if _loaded:
        return
    _loaded = True
    for info in sorted(pkgutil.iter_modules(__path__), key=lambda i: i.name):
        if info.name.endswith("_skill"):
            try:
                importlib.import_module(f"{__name__}.{info.name}")
            except Exception:
                log.exception("Skill %s failed to load and was skipped", info.name)


def build(ctx: Context) -> dict[str, Tool]:
    discover()
    tools: dict[str, Tool] = {}
    for setup in setups():
        try:
            made = setup(ctx)
        except Exception:
            log.exception("Skill setup %s failed and was skipped", getattr(setup, "__name__", "?"))
            continue
        for tool in made:
            if tool.name in tools:
                log.warning("Duplicate tool name '%s' ignored", tool.name)
                continue
            assert tool.risk in RISKS, tool.name
            tools[tool.name] = tool
    return tools
