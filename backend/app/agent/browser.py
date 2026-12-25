"""Browser lifecycle + the robots.txt check."""

import asyncio
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import urlopen
from urllib.robotparser import RobotFileParser

from playwright.async_api import Browser, BrowserContext, Page, Playwright, async_playwright

from app.agent.devtools import ErrorLog, _same_site
from app.agent.netguard import guard_context, may_press

USER_AGENT_TOKEN = "FrictionLabs"
VIEWPORT = {"width": 1280, "height": 800}
# A mid-size Android phone. Playwright's own device descriptor sets the viewport, touch, the
# pixel ratio and a mobile user agent, so sites' responsive CSS and JS behave as on a phone.
MOBILE_DEVICE = "Pixel 7"
ROBOTS_TIMEOUT = 10  # seconds; the standard library reader has no limit of its own


class RobotsDisallowed(Exception):
    pass


def _robots_allows_sync(url: str) -> bool:
    parts = urlsplit(url)
    parser = RobotFileParser(f"{parts.scheme}://{parts.netloc}/robots.txt")
    try:  # blocking network call, so we run it in a thread below
        with urlopen(parser.url, timeout=ROBOTS_TIMEOUT) as reply:
            parser.parse(reply.read().decode("utf-8", "replace").splitlines())
    except HTTPError as e:  # as RobotFileParser does: refused or broken means no, missing means yes
        return e.code not in (401, 403) and 400 <= e.code < 500
    except (OSError, ValueError):
        return True  # robots.txt unreachable: the standard says treat the site as allowed
    return parser.can_fetch(USER_AGENT_TOKEN, url)


async def robots_allows(url: str) -> bool:
    return await asyncio.to_thread(_robots_allows_sync, url)


class BrowserSession:
    """One isolated browser context per persona run: no cookies or storage shared between
    personas, so one persona's signup never affects the next."""

    def __init__(self, headless: bool = True, device: str = "desktop", allow_private: bool = True,
                 safe_hosts: list[str] | None = None):
        """With `safe_hosts` given, nothing is sent to any other host: see `_hold_writes`."""
        self._safe_hosts = safe_hosts
        self._held: set[str] = set()  # "form", "script"
        self._allow_private = allow_private
        self._headless = headless
        self._device = device
        self._pw: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self.page: Page
        self.errors: ErrorLog

    async def __aenter__(self) -> "BrowserSession":
        self._pw = await async_playwright().start()
        self._browser = await self._pw.chromium.launch(headless=self._headless)
        if self._device == "mobile":
            context_args = self._pw.devices[MOBILE_DEVICE]
        else:
            context_args = {"viewport": VIEWPORT}
        if not self._allow_private or self._safe_hosts is not None:
            # Requests made by a service worker would not pass through the guard.
            context_args = {**context_args, "service_workers": "block"}
        self._context = await self._browser.new_context(**context_args)
        if not self._allow_private:
            await guard_context(self._context)
        if self._safe_hosts is not None:  # registered last, so it runs first
            await self._context.route("**/*", self._hold_writes)
        self.page = await self._context.new_page()
        self.errors = ErrorLog(self.page)
        return self

    async def _hold_writes(self, route) -> None:
        """Answer "no content" to anything that would send something to a host that is not safe,
        so it never leaves and the page stays where it was."""
        request = route.request
        if request.method in ("GET", "HEAD", "OPTIONS") or may_press(request.url, self._safe_hosts):
            await route.fallback()
            return
        # A form, or the site's own script. Trackers and pings post all the time.
        if request.is_navigation_request():
            self._held.add("form")
        elif request.resource_type in ("fetch", "xhr") and _same_site(request.url, self.page.url):
            self._held.add("script")
        self.errors.mute(self.page.url)
        await route.fulfill(status=204)

    def take_held(self) -> set[str]:
        """What kinds of send were held back since the last call."""
        held, self._held = self._held, set()
        return held

    async def __aexit__(self, *exc) -> None:
        if self._context:
            await self._context.close()
        if self._browser:
            await self._browser.close()
        if self._pw:
            await self._pw.stop()

    async def open(self, url: str) -> None:
        if not await robots_allows(url):
            raise RobotsDisallowed(f"robots.txt disallows {url}")
        await self.page.goto(url, wait_until="domcontentloaded")
        if not self._allow_private:
            await self.page.wait_for_load_state("load")  # the guard turns redirects into a reload
