"""WhatsApp Web through the JARVIS Chrome window.

Everything here runs on the browser thread (see ThreadedBrowser.run). JARVIS reads the page
itself (the chat list, the open chat's name, the message box) instead of guessing pixels, and
every step is checked afterwards: the chat that opened is compared with the name you asked
for, and a message is only sent if it is exactly what was typed, into the chat it was typed in.

The first time, WhatsApp shows a QR code: scan it with your phone (WhatsApp > Linked devices).
The login is kept in the JARVIS Chrome profile, so that is a one-time step."""
import re
import time

from browser.web import BrowserError, short
from core import stop

URL = "https://web.whatsapp.com/"
NAV_TIMEOUT_MS = 30_000
MAX_MESSAGE = 3000
DRAFT_LIFETIME_SECONDS = 600
MAX_LISTED = 15

CHAT_LIST = "#pane-side"
QR_CODE = 'canvas[aria-label*="QR" i], div[data-testid="qrcode"], div[data-ref]'
SEARCH_BOX = ('div[contenteditable="true"][data-tab="3"], [role="textbox"][aria-label*="Search" i], '
              'input[aria-label*="Search" i]')
COMPOSE_BOX = ('footer div[contenteditable="true"], #main div[contenteditable="true"][data-tab="10"], '
               '#main footer [role="textbox"]')

_TITLES_JS = """() => { const seen = [];
  document.querySelectorAll('#pane-side span[title]').forEach(e => {
    const t = (e.getAttribute('title') || '').trim(); if (t && !seen.includes(t)) seen.push(t); });
  return seen; }"""
_HEADER_JS = """() => { const h = document.querySelector('#main header'); if (!h) return '';
  const t = h.querySelector('span[title]') || h.querySelector('span[dir="auto"]');
  return t ? (t.getAttribute('title') || t.innerText || '').trim() : ''; }"""


# ----- pure helpers (tested without a browser) -----
def norm(text: str) -> str:
    return " ".join((text or "").casefold().split())


def squash(text: str) -> str:
    """Compare typed text with what the box holds, ignoring line breaks and spacing differences."""
    return re.sub(r"\s+", " ", text or "").strip()


def pick_contact(names: list[str], wanted: str) -> list[str]:
    """The names that best match `wanted`, best kind of match only. One result = clear winner,
    several = ambiguous, none = not there. Exact > starts with > has every word > contains."""
    w = norm(wanted)
    if not w:
        return []
    tokens = w.split()
    tiers: list[list[str]] = [[], [], [], []]
    for name in names:
        n = norm(name)
        if n == w:
            tiers[0].append(name)
        elif n.startswith(w):
            tiers[1].append(name)
        elif all(t in n for t in tokens):
            tiers[2].append(name)
        elif w in n:
            tiers[3].append(name)
    for tier in tiers:
        if tier:
            return tier
    return []


# ----- page helpers -----
def _titles(page) -> list[str]:
    return list(page.evaluate(_TITLES_JS) or [])


def _header_title(page) -> str:
    return str(page.evaluate(_HEADER_JS) or "")


def _compose_text(page) -> str:
    return page.locator(COMPOSE_BOX).first.inner_text(timeout=3000)


def _wait_state(page, timeout: float) -> str:
    """'ready' (chat list visible), 'qr' (needs the phone) or 'timeout'."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        stop.check()
        if page.locator(CHAT_LIST).count():
            return "ready"
        if page.locator(QR_CODE).count():
            return "qr"
        time.sleep(0.5)
    return "timeout"


def _wa_page(s):
    page = s._page()
    for p in s.context.pages:                        # use the WhatsApp tab if it is not the current one
        if not p.is_closed() and "web.whatsapp.com" in p.url:
            s.page = page = p
            break
    if "web.whatsapp.com" not in page.url:
        raise BrowserError("WhatsApp Web is not open. Ask me to open WhatsApp first.")
    if not page.locator(CHAT_LIST).count():
        state = _wait_state(page, 6)
        if state == "qr":
            raise BrowserError("WhatsApp is asking you to scan the QR code with your phone first.")
        if state != "ready":
            raise BrowserError("WhatsApp Web has not finished loading its chats yet. Try again in a moment.")
    return page


def _click_title(page, title: str) -> bool:
    for el in page.locator(f"{CHAT_LIST} span[title]").all():
        if (el.get_attribute("title") or "").strip() == title and el.is_visible():
            el.click(timeout=5000)
            return True
    return False


def _search(page, name: str) -> list[str]:
    box = page.locator(SEARCH_BOX).first
    box.click(timeout=5000)
    page.keyboard.press("Control+A")
    page.keyboard.press("Backspace")
    page.keyboard.type(name, delay=30)
    deadline = time.monotonic() + 4
    titles: list[str] = []
    while time.monotonic() < deadline:
        stop.check()
        time.sleep(0.5)
        titles = _titles(page)
        if titles:
            time.sleep(0.6)                           # let the rest of the results arrive
            return _titles(page)
    return titles


# ----- the actions -----
def open_whatsapp(s) -> str:
    def run():
        page = s._page()
        for p in s.context.pages:
            if not p.is_closed() and "web.whatsapp.com" in p.url:
                s.page = page = p
                break
        else:
            page.goto(URL, wait_until="domcontentloaded", timeout=NAV_TIMEOUT_MS)
        s.raise_window(page)
        state = _wait_state(page, 30)
        if state == "ready":
            return "WhatsApp Web is open and signed in."
        if state == "qr":
            raise BrowserError("WhatsApp Web is showing a QR code. On your phone open WhatsApp, Linked devices, "
                               "Link a device, and scan it. You only need to do this once.")
        raise BrowserError("WhatsApp Web did not finish loading. Check the internet connection and try again.")
    return s._guard(run)


def list_chats(s) -> str:
    def run():
        titles = _titles(_wa_page(s))[:MAX_LISTED]
        if not titles:
            return "The chat list is empty on screen."
        return f"{len(titles)} chat(s) visible on the left: " + "; ".join(short(t, 40) for t in titles)
    return s._guard(run)


def open_chat(s, name: str) -> str:
    name = " ".join((name or "").split())
    if not name:
        raise BrowserError("Say whose chat to open.")

    def run():
        page = _wa_page(s)
        found = pick_contact(_titles(page), name)
        where = "the chat list"
        if not found:                                  # not in the loaded part of the left bar: use the search box
            found = pick_contact(_search(page, name), name)
            where = "search"
        if not found:
            page.keyboard.press("Escape")
            raise BrowserError(f"I could not find a chat or contact called '{name}' in the chat list or in search.")
        if len(found) > 1:
            page.keyboard.press("Escape")
            raise BrowserError(f"Several chats match '{name}': " + "; ".join(short(f, 40) for f in found[:5])
                               + ". Say which one.")
        chosen = found[0]
        if not _click_title(page, chosen):
            raise BrowserError(f"I found '{chosen}' but could not click it.")
        deadline = time.monotonic() + 6
        shown = ""
        while time.monotonic() < deadline:
            stop.check()
            shown = _header_title(page)
            if shown and norm(shown) == norm(chosen):
                s._wa_draft = None                     # a typed message belongs to the chat it was typed in
                return f"Opened the chat with '{shown}' (found in {where})."
            time.sleep(0.4)
        raise BrowserError(f"I clicked '{chosen}' but the open chat shows '{shown or 'nothing'}'. Please check the window.")
    return s._guard(run)


def draft_message(s, text: str) -> str:
    text = (text or "").replace("\r\n", "\n").strip()
    if not text:
        raise BrowserError("There is no message to type.")
    if len(text) > MAX_MESSAGE:
        raise BrowserError(f"That message is too long ({len(text)} characters; the limit here is {MAX_MESSAGE}).")

    def run():
        page = _wa_page(s)
        chat = _header_title(page)
        if not chat:
            raise BrowserError("No chat is open. Open one first.")
        page.locator(COMPOSE_BOX).first.click(timeout=5000)
        page.keyboard.press("Control+A")               # replace any older draft instead of adding to it
        page.keyboard.press("Backspace")
        for i, line in enumerate(text.split("\n")):
            if i:
                page.keyboard.press("Shift+Enter")     # a plain Enter would send
            if line:
                page.keyboard.insert_text(line)
        if squash(_compose_text(page)) != squash(text):
            raise BrowserError("I typed the message but the box does not hold exactly that text, so nothing was sent.")
        s._wa_draft = {"chat": chat, "text": text, "time": time.monotonic()}
        return f"Typed the message in the chat with '{chat}' but did NOT send it. Waiting for the user to say send."
    return s._guard(run)


def send_draft(s) -> str:
    draft = getattr(s, "_wa_draft", None)
    if not draft:
        raise BrowserError("There is no typed message waiting to be sent. Ask me to write one first.")
    if time.monotonic() - draft["time"] > DRAFT_LIFETIME_SECONDS:
        s._wa_draft = None
        raise BrowserError("That typed message is too old to send safely. Ask me to type it again.")

    def run():
        page = _wa_page(s)
        chat = _header_title(page)
        if norm(chat) != norm(draft["chat"]):
            raise BrowserError(f"The open chat is now '{chat}', not '{draft['chat']}'. Nothing was sent.")
        if squash(_compose_text(page)) != squash(draft["text"]):
            raise BrowserError("The text in the message box changed after I typed it, so I did not send it.")
        page.locator(COMPOSE_BOX).first.press("Enter")
        deadline = time.monotonic() + 6
        while time.monotonic() < deadline:
            stop.check()
            if not squash(_compose_text(page)):
                s._wa_draft = None
                return f"Sent to '{chat}'. The message box emptied (I can't see the delivery ticks)."
            time.sleep(0.3)
        raise BrowserError("I pressed Enter but the message is still in the box, so it may not have been sent.")
    return s._guard(run)
