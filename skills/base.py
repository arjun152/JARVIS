"""Shared building blocks for skills: Tool, Param, ToolResult and the self-registration hooks.

A skill is one file in this folder. It calls `register_skill(setup)` once at import time;
`setup(ctx)` returns that skill's tools. A skill can also call `register_phrase(fn)` to answer
spoken commands offline, without the language model. Nothing else needs editing.
"""
from dataclasses import dataclass, field
from typing import Any, Callable

RISKS = ("safe", "confirm", "blocked")


@dataclass
class ToolResult:
    ok: bool
    message: str
    undo: dict | None = None        # {"tool": name, "args": {...}, "label": "..."} if this can be reversed


@dataclass(frozen=True)
class Param:
    name: str
    type: type = str
    required: bool = True
    rest: bool = False        # absorbs all remaining words (for free text)
    flag_only: bool = False   # not positional on the command line (set with --into)
    default: Any = None


@dataclass
class Tool:
    name: str
    description: str
    risk: str
    params: list[Param]
    fn: Callable[..., ToolResult] = field(repr=False)
    log: bool = True            # recorded in the action history (set False for read-only tools)
    say_errors: bool = False    # offline commands: speak the real failure reason, not a generic one

    def usage(self) -> str:
        parts = [self.name]
        for p in self.params:
            if p.flag_only:
                parts.append(f"[--{p.name} X]")
            else:
                parts.append(f"<{p.name}>" if p.required else f"[{p.name}]")
        return " ".join(parts)


@dataclass
class Context:
    """What a skill gets when it starts up."""
    cfg: dict
    registry: dict                       # the live registry (skills may look up other tools at call time)
    extras: dict                         # long-lived objects (e.g. the browser) that shutdown() must close
    files: Any = None                    # the shared FileSpace


_SETUPS: list[Callable[[Context], list[Tool]]] = []
_PHRASES: list[tuple[int, int, Callable[[str, str], Any]]] = []


def register_skill(setup: Callable[[Context], list[Tool]]):
    """Decorator: add a skill's setup function. Called once when its file is imported."""
    _SETUPS.append(setup)
    return setup


def register_phrase(fn=None, *, priority: int = 50):
    """Decorator: fn(lowercase_text, original_text) -> (tool_name, kwargs) or None.
    These run before the language model, so they work with no internet.
    Lower priority numbers are tried first (routines and undo use 10 so nothing steals their words)."""
    def add(f):
        _PHRASES.append((priority, len(_PHRASES), f))
        return f
    return add(fn) if fn is not None else add


def setups() -> list[Callable[[Context], list[Tool]]]:
    return list(_SETUPS)


def match_phrase(low: str, said: str):
    for _, _, fn in sorted(_PHRASES, key=lambda item: item[:2]):
        try:
            hit = fn(low, said)
        except Exception:                # one broken skill must never break the others
            hit = None
        if hit:
            return hit
    return None
