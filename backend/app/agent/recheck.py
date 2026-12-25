"""Load each finding's page again, untouched, and see whether it is still true.

Only reading: nothing is clicked, typed or submitted, so this is safe on anybody's site. It
settles the findings that a page shows by itself. The rest are left for a person to judge.
"""

import re

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Page

from app.agent.browser import BrowserSession, robots_allows
from app.agent.perception import Observation, perceive
from app.agent.prober import block_remote_writes

CHECKED = "checked"
_NAMELESS = re.compile(r"^(?:(\d+) )?(\w+?)s? with no accessible name")
_NAMED = re.compile(r'^(\w+) "(.*)"$')


def _control(obs: Observation, element_desc: str):
    if not (m := _NAMED.match(element_desc)):
        return None
    return next((e for e in obs.elements if (e.role, e.name) == m.groups()), None)


async def recheck(page: Page, category: str, element_desc: str) -> bool | None:
    """True or False if this page load settles it, None if it cannot."""
    obs = await perceive(page)
    if category == "unlabelled_control":
        m = _NAMELESS.match(element_desc)
        return m and any(not e.name and e.role == m.group(2) for e in obs.elements)
    if category == "dead_end":
        return not obs.elements and not obs.shadow_ui
    if category == "mouse_only_control":
        el = _control(obs, element_desc)
        return bool(el and el.mouse_only)
    if category == "obscured_element":
        el = _control(obs, element_desc)
        if el is None:
            return False
        box = page.locator(f'[data-fl-id="{el.id}"]')
        try:  # trial: every check a real click makes, without clicking
            await box.click(trial=True, timeout=2000)
        except PlaywrightError as e:
            # Landing on its own wrapper means it is switched off on purpose, not covered.
            return "intercepts pointer events" in str(e) and not await box.evaluate(
                """e => { const r = e.getBoundingClientRect();
                  const top = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
                  return !!top && top.contains(e); }""")
        return False
    return None


async def proof_of(findings: list[tuple[str, str, str]], *, allow_private: bool = True) -> list:
    """For each (category, page address, element): CHECKED if seen again, else None."""
    out: list[str | None] = [None] * len(findings)
    async with BrowserSession(allow_private=allow_private) as browser:
        await browser.page.route("**/*", block_remote_writes([]))
        for i, (category, url, element_desc) in enumerate(findings):
            if not await robots_allows(url):
                continue
            try:
                response = await browser.page.goto(url, wait_until="load", timeout=15000)
                if response is not None and not response.ok:
                    continue
                try:  # pages that fill themselves in after loading
                    await browser.page.wait_for_load_state("networkidle", timeout=6000)
                except PlaywrightError:
                    pass
                await browser.page.wait_for_timeout(1000)
                if await recheck(browser.page, category, element_desc):
                    out[i] = CHECKED
            except PlaywrightError:  # a page that will not load proves nothing
                continue
    return out
