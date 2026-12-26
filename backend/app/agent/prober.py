"""Tries, on each page a persona reached, the things testers rarely do: submit the form empty,
use Back, leave and come back, change a dropdown after typing.

No model is involved. This file only performs and records; app/analysis/probe_checks.py decides
what the records mean, so another recorder could feed the same checks.

Safety: on a site that is neither on this computer nor listed by the owner as safe, it only follows
links, and only ones that do not look like they buy, delete, send or sign out. Nothing is typed or
submitted there.
"""

import asyncio
import re
from urllib.parse import urlsplit

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Page

from app.agent.browser import BrowserSession, robots_allows
from app.agent.devtools import WALLED, _safe_path, _same_site
from app.agent.netguard import may_press
from app.agent.perception import Element, perceive

MAX_PAGES, MAX_CONTROLS = 8, 8
TIMEOUT_MS = 3000
# A field refuses a value of the wrong kind, and then the form never moves on.
VALUES = {"email": "probe@example.com", "password": "Probe-pass-123!", "number": "1",
          "tel": "5550100", "url": "https://example.com", "date": "2026-01-15"}
LONG_TEXT = "Probe text " * 30  # longer than a name or title is usually allowed to be
PROBE_VALUES = {"Probe text", LONG_TEXT, *VALUES.values()}
_DANGEROUS = re.compile(
    r"buy|delete|remove|send|pay|order|checkout|cart|purchase|donate|subscri|unsubscribe|"
    r"log ?out|sign ?out|book|reserve|confirm|submit|download|add|accept|cancel|follow|trash|"
    r"basket|join|apply|vote|like", re.IGNORECASE)

# What is on screen, and what each named text field holds. Values are only ever the probe's own.
SETTLE_SECONDS = 3  # how long a page with nothing on it gets to finish drawing

_STATE_JS = """
() => ({
  url: location.href,
  lines: (document.body ? document.body.innerText : '').split('\\n').map(s => s.trim()).filter(Boolean),
  values: Object.fromEntries([...document.querySelectorAll('input:not([type=hidden]),textarea')]
    .filter(e => !['password', 'checkbox', 'radio', 'submit', 'button'].includes(e.type))
    .map(e => [(e.getAttribute('aria-label') || (e.labels && e.labels[0] && e.labels[0].innerText)
      || e.name || e.id || e.type).trim().slice(0, 50), e.value])),
  invalid: document.querySelectorAll('input:invalid,select:invalid,textarea:invalid').length,
  names: [...document.querySelectorAll('input,select,textarea')]
    .map(e => (e.getAttribute('aria-label') || e.placeholder || '')).filter(Boolean),
  controls: document.querySelectorAll('a[href],button,input,select,textarea,summary').length,
  kind: document.contentType,
})
"""


def safe_to_follow(element: Element, href: str, url: str) -> bool:
    """On real sites: plain same-site links with harmless wording, and nothing else."""
    if element.role != "link" or not href or href.startswith(("mailto:", "tel:", "javascript:")):
        return False
    target = urlsplit(href)
    return (target.netloc in ("", urlsplit(url).netloc)
            and target.path not in ("", urlsplit(url).path)
            and not _DANGEROUS.search(f"{element.name} {href}"))


class Prober:
    def __init__(self, browser: BrowserSession, safe_hosts: list[str] | None = None):
        self.safe_hosts = safe_hosts or []
        self.held = 0  # requests of the site's own that we would not send
        self.page: Page = browser.page
        self._log = browser.errors
        self.records: list[dict] = []
        self._tab: Element | None = None  # opened again after every reload

    async def _open(self, url: str) -> list[Element]:
        answer = await self.page.goto(url, wait_until="load", timeout=15000)
        self._walled = bool(answer) and answer.status in WALLED
        self._log.drain()
        elements = (await perceive(self.page)).elements
        if self._tab is None:
            return elements
        tab = next((e for e in elements if (e.role, e.name) == ("tab", self._tab.name)), None)
        if tab is None:
            return elements
        await self._locate(tab).click(timeout=TIMEOUT_MS)
        await asyncio.sleep(0.3)
        self._log.drain()
        return (await perceive(self.page)).elements

    async def _state(self) -> dict:
        try:
            return await self.page.evaluate(_STATE_JS)
        except PlaywrightError:
            return {}

    def _locate(self, element: Element):
        return self.page.locator(f'[data-fl-id="{element.id}"]')

    async def _click(self, element: Element) -> dict | None:
        """Click and return what changed, or None if the click could not be made."""
        await self._log.start_action()
        try:
            await self._locate(element).click(timeout=TIMEOUT_MS)
            await self.page.wait_for_load_state("domcontentloaded", timeout=TIMEOUT_MS)
        except PlaywrightError:
            return None
        await asyncio.sleep(0.4)
        return await self._log.finish_action()

    async def _type_into_fields(self, elements: list[Element], text: str = "Probe text") -> int:
        typed = 0
        for element in [e for e in elements if e.role in ("textbox", "searchbox")][:MAX_CONTROLS]:
            try:
                box = self._locate(element)
                kind = await box.get_attribute("type", timeout=TIMEOUT_MS) or ""
                await box.fill(VALUES.get(kind, text), timeout=TIMEOUT_MS)
                typed += 1
            except PlaywrightError:  # date or number fields refuse plain text
                pass
        return typed

    async def _plain_link(self, element: Element, url: str) -> bool:
        """Safe by wording and address, and no script or method hung on the link."""
        link = self._locate(element)
        if not safe_to_follow(element, await link.get_attribute("href") or "", url):
            return False
        return not await link.evaluate("e => e.hasAttribute('onclick') || !!e.dataset.method")

    def on_held(self, request) -> None:
        """Whatever goes wrong on this page now may be our doing."""
        if _same_site(request.url, self.page.url):
            self.held += 1
            self._log.mute(self.page.url)

    def _add(self, kind: str, url: str, element: Element | None, **facts) -> None:
        control = f'{element.role} "{element.name}"' if element else "the page"
        self.records.append({"probe": kind, "page": _safe_path(url), "control": control,
                             "errors": self._log.drain(), **facts})

    async def probe_page(self, url: str) -> None:
        self._tab = None
        first = await self._open(url)
        if self._walled:
            return
        await self._probe_view(url, first)
        if not may_press(url, self.safe_hosts):
            return
        seen = {(e.role, e.name) for e in first}
        for tab in [e for e in first if e.role == "tab" and "selected" != e.state][:MAX_CONTROLS]:
            self._tab = tab
            try:
                inside = await self._open(url)
            except PlaywrightError:
                continue
            new = [e for e in inside if (e.role, e.name) not in seen]
            if new:
                await self._probe_view(url, inside, only={(e.role, e.name) for e in new})
        self._tab = None

    async def _probe_view(self, url: str, elements: list[Element],
                          only: set[tuple[str, str]] | None = None) -> None:
        """Press what is on screen; inside a tab, only what that tab added."""
        if only is not None:
            elements = [e for e in elements if (e.role, e.name) in only]
        buttons = [e for e in elements if e.role == "button"][:MAX_CONTROLS]
        if may_press(url, self.safe_hosts):
            for button in buttons:
                await self._submit_empty(url, button)
                await self._submit_long(url, button)
            await self._dropdowns(url)
        await self._back_and_return(url, only)

    async def _submit_empty(self, url: str, button: Element) -> None:
        elements = await self._open(url)
        button = next((e for e in elements if e.id == button.id), None)
        if not button or not await self._locate(button).evaluate(
                "e => !!e.form && e.type === 'submit'"):
            return
        before = await self._state()
        change = await self._click(button)
        if change is not None:
            self._add("submit_empty", url, button, change=change, before=before,
                      after=await self._state())

    async def _submit_long(self, url: str, button: Element) -> None:
        """A very long entry: the limit that forms forget to explain."""
        elements = await self._open(url)
        button = next((e for e in elements if e.id == button.id), None)
        if not button or not await self._locate(button).evaluate(
                "e => !!e.form && e.type === 'submit'"):
            return
        if not await self._type_into_fields(elements, LONG_TEXT):
            return
        before = await self._state()
        change = await self._click(button)
        if change is not None:
            self._add("submit_long", url, button, change=change, before=before,
                      after=await self._state())

    async def _dropdowns(self, url: str) -> None:
        elements = await self._open(url)
        for dropdown in [e for e in elements if e.role in ("dropdown", "combobox", "listbox")][:MAX_CONTROLS]:
            elements = await self._open(url)
            if not await self._type_into_fields(elements):
                return
            before = await self._state()
            try:
                box = self._locate(dropdown)
                options = await box.evaluate("e => [...(e.options || [])].map(o => o.value)")
                if len(options) < 2:
                    continue
                await box.select_option(value=options[-1], timeout=TIMEOUT_MS)
            except PlaywrightError:
                continue
            await asyncio.sleep(0.4)
            self._add("dropdown", url, dropdown, before=before, after=await self._state())

    async def _back_and_return(self, url: str, only: set[tuple[str, str]] | None = None) -> None:
        elements = await self._open(url)
        hrefs = {}
        for e in elements:
            if e.role == "link":
                hrefs[e.id] = await self._locate(e).get_attribute("href")
        if may_press(url, self.safe_hosts):
            movers = [e for e in elements if e.role in ("link", "button", "tab")]
        else:
            movers = [e for e in elements if safe_to_follow(e, hrefs.get(e.id) or "", url)]
        if only is not None:
            movers = [e for e in movers if (e.role, e.name) in only]
        for mover in movers[:MAX_CONTROLS]:
            elements = await self._open(url)
            # Reloading renumbers the page: find the same control again by what it is.
            fresh = None
            for e in elements:
                if (e.role, e.name, e.context) != (mover.role, mover.name, mover.context):
                    continue
                href = await self._locate(e).get_attribute("href") if e.role == "link" else None
                if href == hrefs.get(mover.id):
                    fresh = e
                    break
            if fresh is None or (not may_press(url, self.safe_hosts)
                                 and not await self._plain_link(fresh, url)):
                continue
            typed = may_press(url, self.safe_hosts) and await self._type_into_fields(elements)
            # The tab that is selected now is the way back when the address does not change.
            current = self.page.locator('[aria-selected="true"],[aria-current="page"]').first
            current_name = (await current.inner_text()).strip() if await current.count() else ""
            start = await self._state()
            # A form that was sent ought to be empty afterwards, so note it before clicking.
            sends = await self._locate(fresh).evaluate("e => !!e.form && e.type === 'submit'")
            held = self.held
            change = await self._click(fresh)
            if change is None:
                continue
            away = await self._state()
            if away.get("url", "").startswith("chrome-error:"):
                continue  # it did not load: nothing about the page can be said
            if not away.get("controls") and any(r["status"] in WALLED for r in change.get("requests", [])):
                continue  # a login wall, not a page with no way on
            if not away.get("controls"):  # perhaps still drawing: look again before calling it empty
                await asyncio.sleep(SETTLE_SECONDS)
                away = await self._state()
            if not away.get("controls") and self.held > held:
                continue  # it is blank because we held back what it needed
            if away.get("url") == start.get("url") and away.get("lines") == start.get("lines"):
                continue  # it did not take us anywhere
            back = back_again = None
            if away.get("url") != start.get("url"):
                try:
                    await self.page.go_back(timeout=TIMEOUT_MS)
                    await asyncio.sleep(0.4)
                    back = await self._state()
                except PlaywrightError:
                    pass
            elif current_name and may_press(url, self.safe_hosts):
                try:
                    await self.page.get_by_text(current_name, exact=True).first.click(timeout=TIMEOUT_MS)
                    await asyncio.sleep(0.4)
                    back_again = await self._state()
                except PlaywrightError:
                    pass
            self._add("navigate", url, mover, change=change, typed=bool(typed) and not sends, before=start,
                      after=away, back=back, returned=back_again)


def block_remote_writes(safe_hosts: list[str], on_held=None):
    """The last line of defence: nothing but reading leaves for a host that is not safe to press."""
    async def handle(route) -> None:
        if (route.request.method not in ("GET", "HEAD", "OPTIONS")
                and not may_press(route.request.url, safe_hosts)):
            if on_held:
                on_held(route.request)
            await route.abort()
        else:
            await route.fallback()
    return handle


def pages_to_probe(urls: list[str], safe_hosts: list[str] | None = None) -> list[str]:
    """The first page's own site only, and on real sites nothing whose address sounds like it acts."""
    unique = list(dict.fromkeys(urls))
    if not unique:
        return []
    home = urlsplit(unique[0]).netloc
    return [u for u in unique if urlsplit(u).netloc == home and (
        may_press(u, safe_hosts)
        or not _DANGEROUS.search(f"{urlsplit(u).path}?{urlsplit(u).query}"))][:MAX_PAGES]


async def probe(urls: list[str], *, headless: bool = True, allow_private: bool = True,
                safe_hosts: list[str] | None = None) -> list[dict]:
    """Probe each page once, in a fresh browser. Returns plain records for the checks."""
    async with BrowserSession(headless=headless, allow_private=allow_private) as browser:
        prober = Prober(browser, safe_hosts)
        await browser.page.route("**/*", block_remote_writes(safe_hosts or [], prober.on_held))
        for url in pages_to_probe(urls, safe_hosts):
            if not await robots_allows(url):
                continue
            try:
                await prober.probe_page(url)
            except PlaywrightError:  # one page that will not load must not end the probing
                continue
        return prober.records
