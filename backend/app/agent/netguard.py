"""Keeps a hosted deployment's browser off the private network (ALLOW_PRIVATE_TARGETS=false).

Checking the URL the user typed is not enough: the page can redirect, link or script its way to
an internal address. So every request the browser makes is checked here.

One limit: a hostname that changes its DNS answer between this check and the browser's own lookup
(DNS rebinding) is not caught. A public deployment should also block private ranges in its firewall.
"""

import asyncio
import html
from collections.abc import Callable
from urllib.parse import urljoin, urlsplit

from playwright.async_api import BrowserContext, Error, Route, WebSocketRoute

from app.core.urlcheck import check_target_url

MAX_REDIRECTS = 10


def _public_only(url: str) -> str | None:
    return check_target_url(url, allow_private=False)


async def guard_context(context: BrowserContext,
                        check: Callable[[str], str | None] = _public_only) -> None:
    """`check` returns an error message for a URL that must not be requested, else None."""

    async def refused(url: str) -> bool:
        return await asyncio.to_thread(check, url) is not None  # DNS lookups block

    async def http(route: Route) -> None:
        url = route.request.url
        if await refused(url):
            return await route.abort("blockedbyclient")
        try:
            # Redirects are followed by hand: Playwright does not show us the later hops.
            response = await route.fetch(max_redirects=0)
            for _ in range(MAX_REDIRECTS):
                location = response.headers.get("location")
                if not (300 <= response.status < 400 and location):
                    return await route.fulfill(response=response)
                url = urljoin(url, location)
                if await refused(url):
                    break
                if route.request.is_navigation_request():
                    # A new navigation, so it comes back through this check (and the address
                    # bar shows where we really are).
                    target = html.escape(url, quote=True)
                    return await route.fulfill(
                        content_type="text/html",
                        body=f'<meta http-equiv="refresh" content="0;url={target}">')
                response = await route.fetch(url=url, max_redirects=0)
            await route.abort("blockedbyclient")
        except Error:  # unreachable host, or the page closed while we were fetching
            await route.abort()

    async def websocket(ws: WebSocketRoute) -> None:
        if await refused("http" + ws.url.removeprefix("ws")):  # ws -> http, wss -> https
            await ws.close()
        else:
            ws.connect_to_server()

    await context.route("**/*", http)
    await context.route_web_socket("**/*", websocket)


LOCAL_HOSTS = ("localhost", "127.0.0.1")


def may_press(url: str, safe_hosts: list[str] | None = None) -> bool:
    """This computer, or a host whose owner allows it to be clicked through."""
    host = urlsplit(url).hostname or ""
    return host in LOCAL_HOSTS or host in (safe_hosts or [])
