"""Records what a developer would see go wrong in DevTools: uncaught script errors, console
errors and failed requests. A persona only sees "nothing happened"; this says why.

Only the tested site's own problems are kept. Ad and analytics scripts fail all the time and
are not something the site's visitors, or the owner reading the report, can act on.
"""

import asyncio
import re
from urllib.parse import urlsplit

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Page

SCRIPT_ERROR, FAILED_REQUEST = "script", "request"
MAX_PER_STEP = 5
# 401/403 are usually a login wall or bot protection doing its job, so they are left out.
WALLED = (401, 403)
_BROKEN = lambda status: status in (404, 410) or status >= 500  # noqa: E731
_TYPES = {"document", "xhr", "fetch", "script", "stylesheet"}
_URL = re.compile(r"https?://[^\s)'\"]+")
# 400, 409 and 422 are a server refusing what was sent. Not broken by itself: the detector reports
# one only if the page gave the visitor no explanation.
REJECTED = (400, 409, 422)
MAX_REQUESTS, MAX_LINES = 20, 15
# A long path segment with digits, or an email address, is likely a token or personal data.
_SECRET_SEGMENT = re.compile(r"[^/]*@[^/]*|(?=[^/]*\d)[^/]{16,}")

# Names and filled/empty only, never what a field holds. Storage values are reduced to a number
# inside the page, just to notice a change; the numbers are not stored.
_SNAPSHOT_JS = """
() => {
  const clean = s => (s || '').replace(/\\s+/g, ' ').trim();
  const hash = s => [...s].reduce((h, c) => (h * 31 + c.charCodeAt(0)) | 0, 7);
  const storage = {};
  for (const [where, store] of [['local', localStorage], ['session', sessionStorage]]) {
    for (let i = 0; i < store.length; i++) {
      const key = store.key(i);
      storage[where + ':' + key] = hash(store.getItem(key) || '');
    }
  }
  const fields = {};
  const blocked = [];  // fields for which the browser itself refuses to send the form
  for (const el of document.querySelectorAll('input:not([type=hidden]):not([type=submit]),textarea,select')) {
    const name = clean(el.getAttribute('aria-label') || (el.labels && el.labels[0] && el.labels[0].innerText)
      || el.getAttribute('placeholder') || el.name || el.id || el.type).slice(0, 50);
    fields[name] = ['checkbox', 'radio'].includes(el.type) ? el.checked : el.value !== '';
    if (el.form && !el.form.noValidate && !el.validity.valid) blocked.push(name);
  }
  const shown = e => e.getClientRects().length > 0;
  return {
    url: location.href,
    history: history.length,
    storage,
    fields,
    blocked,
    alerts: [...document.querySelectorAll('[role=alert],[role=status]')].filter(shown)
      .map(e => clean(e.innerText)).filter(Boolean).slice(0, 5),
    lines: (document.body ? document.body.innerText : '').split('\\n').map(clean).filter(Boolean),
  };
}
"""


def _same_site(url: str, page_url: str) -> bool:
    host = urlsplit(url).hostname or ""
    site = (urlsplit(page_url).hostname or "").removeprefix("www.")
    return bool(site) and (host == site or host.endswith("." + site))


def _safe_path(url: str) -> str:
    return _SECRET_SEGMENT.sub(":id", urlsplit(url).path or "/")


def diff(before: dict, after: dict) -> dict:
    """What an action changed, from two snapshots. Pure, so it can be tested without a browser."""
    if not before or not after:
        return {}
    old_path, new_path = _safe_path(before["url"]), _safe_path(after["url"])
    old, new = before["storage"], after["storage"]
    record = {
        "url": [old_path, new_path] if old_path != new_path else None,
        "history": after["history"] - before["history"],
        "storage": sorted(k for k in old.keys() | new.keys() if old.get(k) != new.get(k)),
        "text_added": [line[:200] for line in after["lines"] if line not in before["lines"]],
        "text_removed": [line[:200] for line in before["lines"] if line not in after["lines"]],
        "alerts": after["alerts"],
        "blocked_fields": after.get("blocked", []),
        "filled": [], "emptied": [],
    }
    # On another page the fields are different fields: comparing them would invent lost data.
    if old_path == new_path:
        for name, filled in after["fields"].items():
            was = before["fields"].get(name)
            if was is not None and was != filled:
                record["filled" if filled else "emptied"].append(name)
    record["text_added"] = record["text_added"][:MAX_LINES]
    record["text_removed"] = record["text_removed"][:MAX_LINES]
    return record


def _clean(text: str) -> str:
    # Query strings can carry session tokens: they never belong in a stored report.
    text = _URL.sub(lambda m: m.group(0).split("?")[0], text)
    return " ".join(text.split())[:200]


class ErrorLog:
    def __init__(self, page: Page):
        self._page = page
        self._new: list[dict] = []
        self._requests: dict = {}  # request -> {method, path, status}, for the current action
        self._before: dict = {}
        self._muted: set[str] = set()
        page.on("request", self._on_request)
        page.on("pageerror", self._on_page_error)
        page.on("console", self._on_console)
        page.on("response", self._on_response)
        page.on("requestfailed", self._on_request_failed)

    async def start_action(self) -> None:
        self._requests = {}
        self._before = await self._snapshot()

    async def finish_action(self) -> dict:
        """What the action did, as the browser saw it. Stored for the detectors only: the
        persona is never shown any of it, because a real visitor would not see it."""
        for _ in range(15):  # give answers that are on their way up to 1.5s to arrive
            if all(r["status"] for r in self._requests.values()):
                break
            await asyncio.sleep(0.1)
        record = diff(self._before, await self._snapshot())
        record["requests"] = list(self._requests.values())
        return record

    async def _snapshot(self) -> dict:
        try:
            return await self._page.evaluate(_SNAPSHOT_JS)
        except PlaywrightError:  # the page is in the middle of loading another one
            return {}

    def _on_request(self, request) -> None:
        if (request.resource_type in ("document", "xhr", "fetch")
                and _same_site(request.url, self._page.url or request.url)
                and len(self._requests) < MAX_REQUESTS):
            self._requests[request] = {"method": request.method,
                                       "path": _safe_path(request.url), "status": None}

    def mute(self, url: str) -> None:
        """Record nothing more from this page: we held a request of its back, so what goes wrong
        there may be our doing."""
        self._muted.add(url.split("#")[0])

    def drain(self) -> list[dict]:
        """Everything recorded since the last call."""
        new, self._new = self._new, []
        return new

    def _add(self, kind: str, text: str) -> None:
        if self._page.url.split("#")[0] in self._muted:
            return
        item = {"kind": kind, "text": _clean(text)}
        if item not in self._new and len(self._new) < MAX_PER_STEP:
            self._new.append(item)

    def _on_page_error(self, error) -> None:
        if "violat" in error.message.lower():  # the browser's own policy warnings, not a bug
            return
        sources = _URL.findall(error.stack or "")
        # A stack made up only of other sites' scripts is a third party's bug.
        if sources and not any(_same_site(u, self._page.url) for u in sources):
            return
        self._add(SCRIPT_ERROR, f"{error.name}: {error.message}")

    def _on_console(self, message) -> None:
        # "Failed to load resource" repeats what the response handler already records.
        if (message.type == "error" and not message.text.startswith("Failed to load resource")
                and "violat" not in message.text.lower()
                and _same_site(message.location.get("url", ""), self._page.url)):
            self._add(SCRIPT_ERROR, message.text)

    def _on_response(self, response) -> None:
        request = response.request
        if request in self._requests:
            self._requests[request]["status"] = response.status
        if (_BROKEN(response.status) and request.resource_type in _TYPES
                and _same_site(response.url, self._page.url)):
            self._add(FAILED_REQUEST,
                      f"{request.method} {_safe_path(response.url)} answered {response.status}")

    def _on_request_failed(self, request) -> None:
        reason = request.failure or ""
        if request in self._requests:
            self._requests[request]["status"] = "failed"
        # Aborted = the page moved on; blocked = our own private-address guard.
        if "ERR_ABORTED" in reason or "ERR_BLOCKED" in reason:
            return
        if request.resource_type in _TYPES and _same_site(request.url, self._page.url):
            self._add(FAILED_REQUEST,
                      f"{request.method} {_safe_path(request.url)} failed ({reason})")
