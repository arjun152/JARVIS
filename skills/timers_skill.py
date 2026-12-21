"""Timers and reminders. Local only: they run while JARVIS is open and need no internet."""
import re
import threading
import time

from skills.base import Param, Tool, ToolResult, register_phrase, register_skill

_notifiers = []            # functions called with the message when a timer finishes
_timers: dict[int, dict] = {}
_lock = threading.Lock()
_next = [1]

_UNITS = {"second": 1, "sec": 1, "minute": 60, "min": 60, "hour": 3600, "hr": 3600}
_NUMS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
         "nine": 9, "ten": 10, "fifteen": 15, "sixty": 60}


def add_notifier(fn) -> None:
    """main.py registers how a finished timer reaches the user (speak, show a note, beep)."""
    _notifiers.append(fn)


def parse_duration(text: str) -> int | None:
    """'5 minutes', 'an hour and a half', '1 hour 30 minutes', '90 seconds' -> seconds."""
    low = text.lower().replace("-", " ")
    low = low.replace("half an hour", "30 minutes").replace("an hour and a half", "90 minutes")
    total, found = 0.0, False
    tens = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50}
    ones = {k: v for k, v in _NUMS.items() if 1 <= v <= 9 and k not in ("a", "an")}
    low = re.sub(r"\b(twenty|thirty|forty|fifty) (one|two|three|four|five|six|seven|eight|nine)\b",
                 lambda m: str(tens[m.group(1)] + ones[m.group(2)]), low)
    low = re.sub(r"\b(twenty|thirty|forty|fifty)\b", lambda m: str(tens[m.group(1)]), low)
    for num, unit in re.findall(r"(\d+(?:\.\d+)?|[a-z]+)\s*(seconds?|secs?|minutes?|mins?|hours?|hrs?)\b", low):
        try:
            value = float(num)
        except ValueError:
            value = _NUMS.get(num)
            if value is None:
                continue
        total += value * _UNITS[unit.rstrip("s")]
        found = True
    return int(total) if found and total > 0 else None


def _say(seconds: float) -> str:
    seconds = int(round(seconds))
    if seconds < 60:
        return f"{seconds} second{'s' if seconds != 1 else ''}"
    minutes, sec = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes} minute{'s' if minutes != 1 else ''}" + (f" {sec} seconds" if sec else "")
    hours, minutes = divmod(minutes, 60)
    return f"{hours} hour{'s' if hours != 1 else ''}" + (f" {minutes} minutes" if minutes else "")


def _fire(tid: int) -> None:
    with _lock:
        item = _timers.pop(tid, None)
    if item is None:
        return
    text = f"Your {item['label']} timer is done." if item["label"] else f"Your {_say(item['seconds'])} timer is done."
    for fn in _notifiers:
        try:
            fn(text)
        except Exception:
            pass


@register_skill
def setup(ctx):
    def t_timer(duration: str, label: str = "") -> ToolResult:
        seconds = parse_duration(duration) if not duration.strip().isdigit() else int(duration) * 60
        if not seconds or seconds > 24 * 3600:
            return ToolResult(False, "Tell me a length between a second and 24 hours, like '10 minutes'.")
        with _lock:
            tid = _next[0]
            _next[0] += 1
            timer = threading.Timer(seconds, _fire, args=(tid,))
            timer.daemon = True
            _timers[tid] = {"seconds": seconds, "label": label.strip(), "end": time.monotonic() + seconds, "t": timer}
        timer.start()
        return ToolResult(True, f"Timer set for {_say(seconds)}." + (f" ({label})" if label else ""))

    def t_timers() -> ToolResult:
        with _lock:
            items = sorted(_timers.values(), key=lambda i: i["end"])
        if not items:
            return ToolResult(True, "No timers are running.")
        parts = [f"{_say(max(0, i['end'] - time.monotonic()))} left" + (f" on {i['label']}" if i["label"] else "") for i in items]
        return ToolResult(True, "; ".join(parts) + ".")

    def t_canceltimer() -> ToolResult:
        with _lock:
            items = list(_timers.items())
            _timers.clear()
        for _, item in items:
            item["t"].cancel()
        return ToolResult(True, f"Cancelled {len(items)} timer(s)." if items else "No timers were running.")

    return [
        Tool("timer", "Start a countdown timer that announces when done: <duration like '10 minutes'> [label]", "safe",
             [Param("duration"), Param("label", required=False, rest=True, default="")], t_timer, say_errors=True),
        Tool("timers", "Show running timers", "safe", [], t_timers, log=False),
        Tool("canceltimer", "Cancel all running timers", "safe", [], t_canceltimer, say_errors=True),
    ]


@register_phrase
def phrases(low: str, said: str):
    m = re.fullmatch(r"(?:set|start|create|make)(?: me)?(?: a| an)? (?:timer|alarm|countdown)(?: for| of)? (.+)", low) \
        or re.fullmatch(r"(?:set|start)(?: a| an)? (.+?) (?:timer|alarm|countdown)", low) \
        or re.fullmatch(r"(?:remind me|timer) (?:in|for) (.+)", low)
    if m and parse_duration(m.group(1)):
        return ("timer", {"duration": m.group(1)})
    if re.fullmatch(r"(?:cancel|stop|clear|delete|remove)(?: all| the| my)?(?: running)? (?:timers?|alarms?)", low):
        return ("canceltimer", {})
    if re.fullmatch(r"(?:how (?:much )?(?:time|long) (?:is )?left(?: on (?:the|my) timer)?|(?:what|which) timers? (?:are )?(?:running|set)|(?:show|list|check) (?:my |the )?timers?)", low):
        return ("timers", {})
    return None
