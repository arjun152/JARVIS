"""One Chrome window driven through Playwright, with the same honesty rules as the desktop
actions: every step is checked afterwards and the message says what was actually seen.

Playwright's sync API must be used from the thread that started it. Stage 8 will keep all
browser work on one dedicated thread."""
import logging
import time
from pathlib import Path

from browser.web import BrowserError, normalize_url, profile_dir_name, search_url, short, youtube_url
from core import stop

log = logging.getLogger(__name__)
NAV_TIMEOUT_MS = 30_000
MAX_RESULTS = 8
MAX_PAGE_TEXT = 4000
VIDEO_CHECK_SECONDS = 4

_SEARCH_JS = """() => Array.from(document.querySelectorAll('a'))
  .filter(a => a.querySelector('h3') && a.href.startsWith('http'))
  .slice(0, 8).map(a => ({title: a.querySelector('h3').innerText, href: a.href}))"""
_YOUTUBE_JS = """() => Array.from(document.querySelectorAll('ytd-video-renderer a#video-title'))
  .filter(a => a.href.includes('/watch')).slice(0, 8)
  .map(a => ({title: (a.getAttribute('title') || a.innerText || '').trim(), href: a.href}))"""
_VIDEO_JS = """() => { const v = document.querySelector('video');
  return v ? {paused: v.paused, time: v.currentTime} : null; }"""


def _real_launcher(profile_path: Path):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise BrowserError("Playwright is not installed. Run: .venv\\Scripts\\pip install playwright") from exc
    manager = sync_playwright().start()
    try:
        context = manager.chromium.launch_persistent_context(
            str(profile_path), channel="chrome", headless=False, no_viewport=True,
            chromium_sandbox=True,                             # Playwright adds --no-sandbox by default, which triggers Chrome's warning bar
            ignore_default_args=["--enable-automation"],      # no "controlled by automated software" bar
            args=["--start-maximized"])                       # fills the screen instead of a small 1100x700 window
    except Exception as exc:
        manager.stop()
        raise BrowserError(f"Chrome would not start: {str(exc)[:300]}. If Chrome is already using the JARVIS "
                           "profile, close that window first.") from exc
    return manager, context


_YOUTUBE_PAGE_JS = """() => {
  const seen = new Set(), out = [];
  for (const a of document.querySelectorAll('a[href^="/watch"]')) {
    const title = (a.getAttribute('title') || a.textContent || '').trim();
    if (title.length < 8 || /^[\\d:\\s]+$/.test(title) || seen.has(a.href) || !a.offsetParent) continue;
    const box = a.getBoundingClientRect();
    seen.add(a.href); out.push({title, href: a.href, top: box.top, left: box.left});
  }
  return out;
}"""


def reading_order(items: list, row_gap: float = 80) -> list:
    """Number videos the way people count them: left to right, then the next row down.
    Videos already scrolled off the top are skipped."""
    if not items or any("top" not in i for i in items):
        return items
    visible = [i for i in items if i["top"] >= 0] or items
    rows: list = []
    for item in sorted(visible, key=lambda i: i["top"]):
        if rows and item["top"] - rows[-1][0]["top"] <= row_gap:
            rows[-1].append(item)
        else:
            rows.append([item])
    return [i for row in rows for i in sorted(row, key=lambda i: i["left"])]


class BrowserSession:
    def __init__(self, data_root: Path, launcher=None):
        self.data_root = Path(data_root)
        self.launcher = launcher or _real_launcher
        self.manager = None
        self.context = None
        self.page = None
        self.profile = None
        self.results: list[dict] = []

    # ----- lifecycle -----
    @property
    def running(self) -> bool:
        return self.context is not None

    def open(self, profile: str = "default") -> str:
        if self.running:
            if (profile or "default").lower() == self.profile:
                return f"The browser is already open (profile '{self.profile}')."
            raise BrowserError(f"The browser is open with profile '{self.profile}'. Run browserclose first.")
        folder = self.data_root / profile_dir_name(profile)
        folder.mkdir(parents=True, exist_ok=True)
        self.manager, self.context = self.launcher(folder)
        self.profile = (profile or "default").lower()
        self.page = self.context.pages[0] if self.context.pages else self.context.new_page()
        return f"Opened Chrome with the JARVIS '{self.profile}' profile (separate from your everyday Chrome)."

    def close(self) -> str:
        if not self.running:
            if self.manager is not None:
                self._release()
            return "The browser was not open."
        self._release()
        return "Closed the browser."

    def _release(self) -> None:
        """Shut down Chrome and Playwright completely. Playwright must be stopped before it can
        be started again in the same program, otherwise it complains about an asyncio loop."""
        for step in (lambda: self.context.close(), lambda: self.manager.stop()):
            try:
                step()
            except Exception:
                pass
        self.manager = self.context = self.page = None
        self.results = []

    def _reset_after_loss(self, detail: str = "") -> BrowserError:
        self._release()
        hint = f" (Playwright said: {detail[:160]})" if detail else ""
        return BrowserError("The browser window was closed or crashed. Run browseropen to start it again."
                            + hint)

    def _page(self):
        if not self.running:
            self.open("default")           # opening on first use is part of "go to a site"
        try:
            if self.page is None or self.page.is_closed():
                live = [p for p in self.context.pages if not p.is_closed()]
                self.page = live[-1] if live else self.context.new_page()
        except Exception as exc:
            raise self._reset_after_loss(str(exc)) from exc
        return self.page

    def _guard(self, fn):
        """Run browser code; if the window vanished, say so instead of crashing."""
        try:
            return fn()
        except BrowserError:
            raise
        except stop.Stopped:
            raise
        except Exception as exc:
            text = str(exc)
            lowered = text.lower()
            if any(mark in lowered for mark in ("has been closed", "target closed", "browser closed",
                                                "disconnected", "connection closed")):
                log.warning("Browser lost: %s", text)
                raise self._reset_after_loss(text.splitlines()[0] if text else "") from exc
            raise BrowserError(f"{type(exc).__name__}: {text.splitlines()[0][:300] if text else ''}") from exc

    # ----- navigation -----
    def raise_window(self, page=None) -> None:
        """Bring the JARVIS Chrome window to the front and un-minimize it (best effort)."""
        try:
            page = page or self._page()
            page.bring_to_front()
            cdp = self.context.new_cdp_session(page)
            window = cdp.send("Browser.getWindowForTarget")
            if window.get("bounds", {}).get("windowState") == "minimized":
                cdp.send("Browser.setWindowBounds", {"windowId": window["windowId"], "bounds": {"windowState": "normal"}})
            cdp.detach()
        except Exception as exc:
            log.debug("Could not raise the browser window: %s", exc)

    def _goto(self, url: str) -> str:
        def run():
            page = self._page()
            self.raise_window(page)
            response = page.goto(url, wait_until="domcontentloaded", timeout=NAV_TIMEOUT_MS)
            if response is not None and response.status >= 400:
                raise BrowserError(f"The site answered with error {response.status} for {url}.")
            return f"{short(page.title(), 80) or '(no title)'} — {page.url}"
        return self._guard(run)

    def go(self, url: str) -> str:
        return "Opened: " + self._goto(normalize_url(url))

    def _list_links(self, script: str, kind: str, what: str) -> str:
        page = self._page()
        items = self._guard(lambda: page.evaluate(script))
        self.results = reading_order([i for i in (items or []) if i.get("href")])[:MAX_RESULTS]
        if not self.results:
            raise BrowserError(f"The {what} page opened but I could not read any results from it "
                               f"(it may be a consent, sign-in or captcha page). Page: {short(page.title())}")
        lines = [f"  {n}. {short(r['title'])}" for n, r in enumerate(self.results, 1)]
        return f"{len(self.results)} {kind}:\n" + "\n".join(lines) + "\nUse: openresult <number>"

    def websearch(self, query: str) -> str:
        url = search_url(query)
        opened = self._goto(url)
        if "/sorry/" in self.page.url:
            raise BrowserError("Google is asking for a captcha check. Solve it in the window, then try again.")
        return f"Searched for '{query}' ({opened})\n" + self._list_links(_SEARCH_JS, "result(s)", "search results")

    def youtube(self, query: str) -> str:
        url = youtube_url(query)
        self._goto(url)
        page = self._page()
        self._guard(lambda: page.wait_for_selector("ytd-video-renderer a#video-title", timeout=10_000))
        return f"YouTube search for '{query}'\n" + self._list_links(_YOUTUBE_JS, "video(s)", "YouTube results")

    def _on_youtube_home(self) -> bool:
        try:
            return str(self._page().url).rstrip("/").endswith("youtube.com")
        except Exception:
            return False

    def openresult(self, number: int) -> str:
        page = self._page() if self.running or not self.results else None
        url = str(page.url) if page is not None else ""
        # count what is on screen now; on a video page keep the list the video was chosen from
        if "youtube.com" in url and ("/watch" not in url or not self.results):
            saved = self.results
            try:
                self._list_links(_YOUTUBE_PAGE_JS, "video(s)", "YouTube")
            except BrowserError:
                if not saved:
                    raise
                self.results = saved
        if not self.results:
            raise BrowserError("There are no listed results. Run websearch or youtube first.")
        if not 1 <= number <= len(self.results):
            raise BrowserError(f"Choose a number from 1 to {len(self.results)}.")
        item = self.results[number - 1]
        opened = self._goto(normalize_url(item["href"]))
        page = self._page()
        if "/watch" not in page.url:
            return f"Opened result {number}: {opened}"
        deadline = time.monotonic() + VIDEO_CHECK_SECONDS
        state = None
        while time.monotonic() < deadline:
            stop.check()
            state = self._guard(lambda: page.evaluate(_VIDEO_JS))
            if state and not state["paused"] and state["time"] > 0:
                return f"Playing video {number}: {opened}"
            time.sleep(0.5)
        if state is None:
            return f"Opened result {number}: {opened}. I could not find a video player on the page."
        return (f"Opened result {number}: {opened}. The video is NOT playing yet (autoplay may be blocked). "
                "Try: webpress k")

    def webback(self) -> str:
        page = self._page()
        response = self._guard(lambda: page.go_back(wait_until="domcontentloaded", timeout=NAV_TIMEOUT_MS))
        if response is None:
            return "There is nothing to go back to."
        return f"Went back to: {short(page.title(), 80)} — {page.url}"

    # ----- reading -----
    def webinfo(self) -> str:
        page = self._page()
        def run():
            text = ""
            try:                                  # the article itself, not the menus around it
                main = page.locator("article, main, [role=main]")
                if main.count():
                    text = main.first.inner_text(timeout=2000)
            except Exception:
                pass
            if len(text) < 500:
                text = page.inner_text("body", timeout=5000)
            return " ".join(text.split())[:MAX_PAGE_TEXT]
        body = self._guard(run)
        return f"{short(page.title(), 80) or '(no title)'} — {page.url}\n{body}"

    # ----- interacting -----
    def _visible(self, locator) -> list:
        return [el for el in locator.all() if el.is_visible()]

    def _find_clickable(self, page, text: str):
        for exact in (True, False):
            for kind in ("button", "link", "text"):
                loc = page.get_by_text(text, exact=exact) if kind == "text" else page.get_by_role(kind, name=text, exact=exact)
                found = self._visible(loc)
                if len(found) == 1:
                    return found[0]
                if len(found) > 1:
                    raise BrowserError(f"{len(found)} visible things match '{text}'. Use more specific text.")
        raise BrowserError(f"I could not find a visible button, link or text matching '{text}'.")

    def webclick(self, text: str) -> str:
        def run():
            page = self._page()
            element = self._find_clickable(page, text)
            before_url, before_title, before_tabs = page.url, page.title(), len(self.context.pages)
            element.click(timeout=10_000)
            try:
                page.wait_for_load_state("domcontentloaded", timeout=5000)
            except Exception:
                pass
            time.sleep(0.5)
            live = [p for p in self.context.pages if not p.is_closed()]
            if len(live) > before_tabs:
                self.page = live[-1]
                return f"Clicked '{text}'. It opened a new tab: {short(self.page.title(), 80)} — {self.page.url}"
            if page.url != before_url or page.title() != before_title:
                return f"Clicked '{text}'. The page is now: {short(page.title(), 80)} — {page.url}"
            return f"Clicked '{text}', but the page did not visibly change (the result can't be confirmed)."
        return self._guard(run)

    def webfill(self, field: str, text: str) -> str:
        def run():
            page = self._page()
            finders = (lambda: page.get_by_label(field), lambda: page.get_by_placeholder(field),
                       lambda: page.get_by_role("searchbox", name=field), lambda: page.get_by_role("textbox", name=field))
            target = None
            for finder in finders:
                found = self._visible(finder())
                if len(found) > 1:
                    raise BrowserError(f"{len(found)} fields match '{field}'. Use a more specific label.")
                if found:
                    target = found[0]
                    break
            if target is None:
                raise BrowserError(f"I could not find a visible field called '{field}'.")
            kind = (target.get_attribute("type") or "").lower()
            autocomplete = (target.get_attribute("autocomplete") or "").lower()
            if kind == "password" or "password" in autocomplete or autocomplete.startswith("cc-"):
                raise BrowserError("JARVIS never types into password or card fields. Enter those yourself.")
            target.fill(text, timeout=10_000)
            if target.input_value() != text:
                raise BrowserError(f"Typed into '{field}', but the field does not contain the text afterwards.")
            return f"Filled '{field}' with {len(text)} character(s) (not submitted)."
        return self._guard(run)

    def webpress(self, key: str) -> str:
        page = self._page()
        self._guard(lambda: page.keyboard.press(key))
        return f"Pressed {key} in the browser. (The effect can't be confirmed; use webinfo to look.)"

    # ----- tabs -----
    def _live_pages(self) -> list:
        self._page()
        return [p for p in self.context.pages if not p.is_closed()]

    def tabs(self) -> str:
        pages = self._live_pages()
        current = self.page
        lines = [f"  {n}. {'* ' if p is current else ''}{short(p.title(), 60)} — {p.url}" for n, p in enumerate(pages, 1)]
        return f"{len(pages)} tab(s) (* = current):\n" + "\n".join(lines)

    def newtab(self, url: str = "") -> str:
        self._page()
        self.page = self.context.new_page()
        return "Opened a new tab." if not url else "New tab. Opened: " + self._goto(normalize_url(url))

    def switchtab(self, number: int) -> str:
        pages = self._live_pages()
        if not 1 <= number <= len(pages):
            raise BrowserError(f"Choose a tab from 1 to {len(pages)}.")
        self.page = pages[number - 1]
        self._guard(lambda: self.page.bring_to_front())
        return f"Switched to tab {number}: {short(self.page.title(), 60)}"

    def closetab(self) -> str:
        pages = self._live_pages()
        title = short(self.page.title(), 60)
        self._guard(lambda: self.page.close())
        self.page = None
        remaining = len(pages) - 1
        return f"Closed tab '{title}'. {remaining} tab(s) left."
