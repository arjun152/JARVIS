"""Open applications by name (offline) and search the apps JARVIS knows."""
import re

from automation import apps
from skills.base import Param, Tool, ToolResult, register_phrase, register_skill

_index_holder: dict = {}


def _index(ctx_cfg: dict) -> apps.AppIndex:
    if "i" not in _index_holder:
        _index_holder["i"] = apps.AppIndex(aliases=ctx_cfg["automation"]["app_aliases"])
    return _index_holder["i"]


@register_skill
def setup(ctx):
    auto = ctx.cfg["automation"]

    def t_launch(name: str) -> ToolResult:
        res = _index(ctx.cfg).resolve(name)
        if res is None:
            return ToolResult(False, f"I couldn't find an app called '{name}'. Try the 'apps' action to search.")
        ok, msg = apps.launch(res, float(auto["launch_timeout_seconds"]), auto.get("reuse_running", apps.DEFAULT_REUSE))
        return ToolResult(ok, msg)

    def t_apps(filter: str = "") -> ToolResult:
        names = [n for n in _index(ctx.cfg).names() if filter.lower() in n]
        shown = ", ".join(names[:60])
        return ToolResult(True, f"{len(names)} app(s) known" + (f": {shown}" if names else "") +
                          (" ..." if len(names) > 60 else ""))

    return [
        Tool("launch", "Open an application by name", "safe", [Param("name", rest=True)], t_launch),
        Tool("apps", "Search known applications", "safe", [Param("filter", required=False, rest=True)], t_apps, log=False),
    ]


_cfg_ref: dict = {}


@register_skill
def _remember_cfg(ctx):
    _cfg_ref["cfg"] = ctx.cfg
    return []


@register_phrase
def phrases(low: str, said: str):
    """'open the calculator', 'launch my notepad', 'open notepad and calculator' (each must be a known app)."""
    m = re.fullmatch(r"(?:open|launch|start|run)\s+(?:up\s+)?(.+)", low)
    cfg = _cfg_ref.get("cfg")
    if not m or cfg is None:
        return None
    names = [re.sub(r"^(?:the|my|microsoft|ms)\s+", "", n.strip()) for n in re.split(r"\s*(?:,|\band\b)\s*", m.group(1)) if n.strip()]
    if len(names) != 1 or len(names[0].split()) > 3 or names[0] in ("it", "that", "this"):
        return None
    if names[0] == "paint" or re.search(r"\b(then|type|draw|play|search)\b", names[0]):
        return None
    index = _index(cfg)
    return ("launch", {"name": names[0]}) if index.resolve(names[0]) else None
