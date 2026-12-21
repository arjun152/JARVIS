"""'What did you just do?' and 'undo that'."""
import re

from core import history
from skills.base import Tool, ToolResult, register_phrase, register_skill


@register_skill
def setup(ctx):
    def t_whatdid() -> ToolResult:
        return ToolResult(True, history.default().describe_recent(3))

    def t_undo() -> ToolResult:
        from automation import actions            # late import: actions imports skills
        hist = history.default()
        group = hist.last_group()
        if not group:
            return ToolResult(False, "There is nothing to undo.")
        done, skipped = [], []
        for entry in group:                        # newest first
            if not entry.undo:
                skipped.append(entry)
                continue
            tool = ctx.registry.get(entry.undo["tool"])
            if tool is None:
                skipped.append(entry)
                continue
            with history.suppressed():
                result = actions.execute(tool, **entry.undo["args"])
            if not result.ok:
                tail = f" Done so far: {'; '.join(done)}." if done else ""
                return ToolResult(False, f"I couldn't undo that: {result.message}{tail}")
            hist.mark_undone(entry)
            done.append(entry.undo.get("label", entry.summary))
        if not done:
            what = skipped[0].summary if skipped else "that"
            return ToolResult(False, f"I can't undo that one ({what}). I only know how to reverse file moves, "
                                     "renames, volume, brightness and mute.")
        note = f" I couldn't reverse {len(skipped)} other step(s)." if skipped else ""
        return ToolResult(True, "Undone: " + "; ".join(done) + "." + note)

    return [
        Tool("whatdid", "Say what JARVIS did most recently", "safe", [], t_whatdid, log=False, say_errors=True),
        Tool("undo", "Undo the last thing JARVIS did, when it can be reversed (file moves and renames, volume, "
                     "brightness, mute)", "safe", [], t_undo, log=False, say_errors=True),
    ]


@register_phrase(priority=10)
def phrases(low: str, said: str):
    if re.fullmatch(r"(?:what (?:did|have) you (?:just )?(?:do|done)(?: just now| so far| last)?|what was that|what have you been doing|"
                    r"what did you just do|show (?:me )?(?:my |the )?(?:action )?history|what (?:was|is) the last thing you did)", low):
        return ("whatdid", {})
    if re.fullmatch(r"(?:please )?(?:undo|revert|reverse)(?: that| it| this| the last (?:thing|action|change|move)| last action)?|"
                    r"take (?:that|it) back|put (?:it|that|them) back|go back to how it was", low):
        return ("undo", {})
    return None
