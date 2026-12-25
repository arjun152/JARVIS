"""Routines: say 'work mode' and JARVIS runs a list of steps in one go.

Edit routines.json (in your JARVIS data folder, %APPDATA%\\Jarvis). Each routine is a list of
ordinary JARVIS actions written the way you would type them after '--do':

    {"work mode": ["setbrightness 70", "setvolume 20", "launch notepad"]}

Only safe actions are allowed (nothing that asks for confirmation, no nested routines).
The file is re-read every time, so edits apply immediately.
"""
import json
import logging
import re

from core import paths, stop
from skills.base import Param, Tool, ToolResult, register_phrase, register_skill

log = logging.getLogger(__name__)
EXAMPLE = {"work mode": ["setbrightness 70", "setvolume 20", "launch notepad"],
           "movie mode": ["setbrightness 40", "setvolume 60"]}
BUILTIN_MODES = {
    "gaming mode": ["setbrightness 100", "setvolume 80"],
    "movie mode": ["setbrightness 40", "setvolume 70"],
    "study mode": ["setbrightness 70", "setvolume 15", "launch notepad"],
    "night mode": ["setbrightness 20", "setvolume 15"],
    "music mode": ["setvolume 50", "openchrome music.youtube.com"],
}
_NOT_ALLOWED = {"routine", "routines", "undo"}


def routines_file():
    return paths.app_dir() / "routines.json"


def load_routines() -> dict[str, list[str]]:
    path = routines_file()
    if not path.exists():
        try:
            path.write_text(json.dumps(EXAMPLE, indent=2), encoding="utf-8")
        except OSError:
            return dict(EXAMPLE)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        log.warning("routines.json unreadable: %s", exc)
        return {}
    if not isinstance(data, dict):
        return {}
    mine = {str(k).strip().lower(): [str(s) for s in v] for k, v in data.items()
            if isinstance(v, list) and all(isinstance(s, str) for s in v)}
    return {**BUILTIN_MODES, **mine}               # your own routines.json wins


def _words(step: str) -> list[str]:
    return [w[1:-1] if len(w) > 1 and w[0] == w[-1] == '"' else w for w in re.findall(r'"[^"]*"|\S+', step)]


@register_skill
def setup(ctx):
    def t_routine(name: str) -> ToolResult:
        from automation import actions            # late import: actions imports skills
        key = re.sub(r"\s+", " ", name.strip().lower())
        steps = load_routines().get(key)
        if steps is None:
            known = ", ".join(sorted(load_routines())) or "none yet"
            return ToolResult(False, f"I don't have a routine called '{name}'. I know: {known}.")
        ok_count, problems = 0, []
        for step in steps:
            stop.check()
            words = _words(step)
            tool = ctx.registry.get(words[0].lower()) if words else None
            if tool is None or tool.name in _NOT_ALLOWED:
                problems.append(f"'{step}' is not an action I know")
                continue
            if tool.risk != "safe":
                problems.append(f"'{step}' needs confirmation, so routines skip it")
                continue
            try:
                kwargs = actions.bind_cli(tool, words[1:])
            except actions.ToolArgError as exc:
                problems.append(f"'{step}': {exc}")
                continue
            result = actions.execute(tool, **kwargs)
            if result.ok:
                ok_count += 1
            else:
                problems.append(f"'{step}' failed")
        text = f"{key.title()}: {ok_count} of {len(steps)} steps done."
        if problems:
            text += " Problems: " + "; ".join(problems) + "."
        return ToolResult(not problems or ok_count > 0, text)

    def t_routines() -> ToolResult:
        found = load_routines()
        if not found:
            return ToolResult(True, f"You have no routines yet. Add some in {routines_file()}.")
        return ToolResult(True, "Your routines: " + ", ".join(sorted(found)) + ".")

    return [
        Tool("routine", "Run a saved routine (a list of actions) by name, e.g. 'work mode'", "safe",
             [Param("name", rest=True)], t_routine, log=False, say_errors=True),
        Tool("routines", "List saved routines", "safe", [], t_routines, log=False),
    ]


@register_phrase(priority=10)
def phrases(low: str, said: str):
    if re.fullmatch(r"(?:what|which|list|show)(?: me)?(?: are)?(?: my| the)?(?: saved)? routines?(?: do i have)?|my routines", low):
        return ("routines", {})
    names = load_routines()
    if not names:
        return None
    m = re.fullmatch(r"(?:(?:start|run|activate|enable|begin|switch to|go to|turn on|enter|launch|open)\s+)?(?:my |the )?(.+?)(?:\s+(?:on|please))?", low)
    if m and m.group(1) in names:
        return ("routine", {"name": m.group(1)})
    return None
