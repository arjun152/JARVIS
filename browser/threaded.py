"""Run every BrowserSession call on one dedicated thread (Playwright's sync API requires it)."""
from concurrent.futures import ThreadPoolExecutor


class ThreadedBrowser:
    def __init__(self, session):
        self._session = session
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="browser")

    def run(self, fn, *args, **kwargs):
        """Run fn(session, *args) on the browser thread (for helpers that drive the page directly)."""
        return self._pool.submit(fn, self._session, *args, **kwargs).result()

    def __getattr__(self, name):
        value = getattr(self._session, name)
        if not callable(value):
            return value

        def call(*args, **kwargs):
            return self._pool.submit(value, *args, **kwargs).result()
        return call
