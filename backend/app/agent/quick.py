"""Quick check: walk a site's plain links and run the checks that need no tester and no model.

Reading only. On a site that is not safe to press, only links with harmless wording are followed
and nothing that is not a plain read is sent.
"""

from urllib.parse import urlsplit

from playwright.async_api import Error as PlaywrightError

from app.agent.browser import BrowserSession, robots_allows
from app.agent.devtools import _safe_path
from app.agent.netguard import may_press
from app.agent.perception import Element, perceive
from app.agent.prober import block_remote_writes, safe_to_follow
from app.analysis.aggregator import DEAD_END, UNLABELLED, norm_page, unnamed_finding
from app.core.config import Settings

MAX_PAGES = 8

_LINKS_JS = """list => list.filter(a => !a.onclick && !a.dataset.method && !a.hasAttribute('download'))
  .map(a => [a.href.split('#')[0], a.innerText || a.getAttribute('aria-label') || ''])"""


async def crawl(start: str, settings: Settings) -> tuple[list[str], list[dict]]:
    """The pages reached, breadth first, and what was wrong with them on arrival."""
    safe = settings.replay_safe_hosts
    home, queue, seen, pages, found = urlsplit(start).netloc, [start], {start}, [], {}
    async with BrowserSession(allow_private=settings.allow_private_targets) as browser:
        await browser.page.route("**/*", block_remote_writes(safe))
        while queue and len(pages) < MAX_PAGES:
            url = queue.pop(0)
            if not await robots_allows(url):
                continue
            try:
                await browser.page.goto(url, wait_until="load", timeout=15000)
                sig = (await perceive(browser.page)).signals()
                links = await browser.page.eval_on_selector_all("a[href]", _LINKS_JS)
            except PlaywrightError:
                if url == start:
                    raise  # nothing to check: say the run failed
                continue
            pages.append(url)
            page = norm_page(_safe_path(url))
            for item in sig.get("unnamed", []):
                element, description = unnamed_finding(item)
                found.setdefault((page, element), {"page": page, "category": UNLABELLED,
                                                   "element": element, "description": description})
            if sig.get("n_controls") == 0 and not sig.get("shadow_ui"):
                found[(page, DEAD_END)] = {
                    "page": page, "category": DEAD_END,
                    "element": "page with no links, buttons or fields",
                    "description": "The page has no links, buttons or fields, so there is no way "
                                   "forward or out except the browser's Back button."}
            for href, name in links:
                if urlsplit(href).netloc != home or href in seen:
                    continue
                if may_press(href, safe) or safe_to_follow(
                        Element(0, "link", name, ""), href, url):
                    seen.add(href)
                    queue.append(href)
    return pages, list(found.values())
