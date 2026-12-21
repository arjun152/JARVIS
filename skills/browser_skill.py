"""The JARVIS Chrome window: search, YouTube, tabs, clicking and filling pages.
Needs a long-lived session, so use the window/terminal UI or 'run.bat --browse'."""
from browser import session as browser_session
from browser.threaded import ThreadedBrowser
from core import paths
from skills.base import Param, Tool, ToolResult, register_skill

BROWSER_TOOLS = {"browseropen", "browserclose", "go", "websearch", "youtube", "openresult", "webinfo", "webclick",
                 "webfill", "webpress", "webback", "tabs", "newtab", "switchtab", "closetab"}


@register_skill
def setup(ctx):
    web = ThreadedBrowser(browser_session.BrowserSession(paths.app_dir()))
    ctx.extras["web"] = web          # actions.shutdown() closes it when JARVIS exits

    def wrap(fn):
        return lambda **kw: ToolResult(True, fn(**kw))

    rest = lambda name: [Param(name, rest=True)]          # noqa: E731
    return [
        Tool("browseropen", "Open the JARVIS Chrome window: [profile]", "safe",
             [Param("profile", required=False, default="default")], wrap(web.open)),
        Tool("browserclose", "Close the JARVIS Chrome window", "safe", [], wrap(web.close)),
        Tool("go", "Open a web address, e.g. youtube.com", "safe", rest("url"), wrap(web.go)),
        Tool("websearch", "Google search; lists the results", "safe", rest("query"), wrap(web.websearch), log=False),
        Tool("youtube", "Search YouTube; lists the videos", "safe", rest("query"), wrap(web.youtube), log=False),
        Tool("openresult", "Open result number N from the last list", "safe", [Param("number", int)], wrap(web.openresult)),
        Tool("webinfo", "Show the title, address and text of the current page", "safe", [], wrap(web.webinfo), log=False),
        Tool("webclick", "Click a button or link by its visible text", "confirm", rest("text"), wrap(web.webclick)),
        Tool("webfill", "Type into a page field (never passwords): <field> <text>", "safe",
             [Param("field"), Param("text", rest=True)], wrap(web.webfill)),
        Tool("webpress", "Press a key in the browser, e.g. enter or k", "confirm", [Param("key")], wrap(web.webpress)),
        Tool("webback", "Go back one page", "safe", [], wrap(web.webback)),
        Tool("tabs", "List the open browser tabs", "safe", [], wrap(web.tabs), log=False),
        Tool("newtab", "Open a new tab: [address]", "safe", [Param("url", required=False, rest=True, default="")], wrap(web.newtab)),
        Tool("switchtab", "Switch to tab number N", "safe", [Param("number", int)], wrap(web.switchtab)),
        Tool("closetab", "Close the current tab", "safe", [], wrap(web.closetab)),
    ]
