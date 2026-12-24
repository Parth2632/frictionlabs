"""Records what a developer would see go wrong in DevTools: uncaught script errors, console
errors and failed requests. A persona only sees "nothing happened"; this says why.

Only the tested site's own problems are kept. Ad and analytics scripts fail all the time and
are not something the site's visitors, or the owner reading the report, can act on.
"""

import re
from urllib.parse import urlsplit

from playwright.async_api import Page

SCRIPT_ERROR, FAILED_REQUEST = "script", "request"
MAX_PER_STEP = 5
# 401/403 are usually a login wall or bot protection doing its job, so they are left out.
_BROKEN = lambda status: status in (404, 410) or status >= 500  # noqa: E731
_TYPES = {"document", "xhr", "fetch", "script", "stylesheet"}
_URL = re.compile(r"https?://[^\s)'\"]+")


def _same_site(url: str, page_url: str) -> bool:
    host = urlsplit(url).hostname or ""
    site = (urlsplit(page_url).hostname or "").removeprefix("www.")
    return bool(site) and (host == site or host.endswith("." + site))


def _clean(text: str) -> str:
    # Query strings can carry session tokens: they never belong in a stored report.
    text = _URL.sub(lambda m: m.group(0).split("?")[0], text)
    return " ".join(text.split())[:200]


class ErrorLog:
    def __init__(self, page: Page):
        self._page = page
        self._new: list[dict] = []
        page.on("pageerror", self._on_page_error)
        page.on("console", self._on_console)
        page.on("response", self._on_response)
        page.on("requestfailed", self._on_request_failed)

    def drain(self) -> list[dict]:
        """Everything recorded since the last call."""
        new, self._new = self._new, []
        return new

    def _add(self, kind: str, text: str) -> None:
        item = {"kind": kind, "text": _clean(text)}
        if item not in self._new and len(self._new) < MAX_PER_STEP:
            self._new.append(item)

    def _on_page_error(self, error) -> None:
        sources = _URL.findall(error.stack or "")
        # A stack made up only of other sites' scripts is a third party's bug.
        if sources and not any(_same_site(u, self._page.url) for u in sources):
            return
        self._add(SCRIPT_ERROR, f"{error.name}: {error.message}")

    def _on_console(self, message) -> None:
        # "Failed to load resource" repeats what the response handler already records.
        if (message.type == "error" and not message.text.startswith("Failed to load resource")
                and _same_site(message.location.get("url", ""), self._page.url)):
            self._add(SCRIPT_ERROR, message.text)

    def _on_response(self, response) -> None:
        request = response.request
        if (_BROKEN(response.status) and request.resource_type in _TYPES
                and _same_site(response.url, self._page.url)):
            self._add(FAILED_REQUEST,
                      f"{request.method} {urlsplit(response.url).path} answered {response.status}")

    def _on_request_failed(self, request) -> None:
        reason = request.failure or ""
        # Aborted = the page moved on; blocked = our own private-address guard.
        if "ERR_ABORTED" in reason or "ERR_BLOCKED" in reason:
            return
        if request.resource_type in _TYPES and _same_site(request.url, self._page.url):
            self._add(FAILED_REQUEST,
                      f"{request.method} {urlsplit(request.url).path} failed ({reason})")
