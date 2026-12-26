"""Run axe-core (vendored, MPL-2.0) on the pages a run reached and keep its definite violations.

Read-only. axe separates what it can prove ("violations") from what a person must judge
("incomplete"); only the first are used. Rules this project already covers another way, such as
unnamed buttons and links, are left out.
"""

import re
from pathlib import Path

from playwright.async_api import Error as PlaywrightError

from app.agent.browser import BrowserSession, robots_allows
from app.agent.devtools import WALLED, _safe_path
from app.agent.prober import block_remote_writes, pages_to_probe

AXE = Path(__file__).resolve().parents[1] / "vendor" / "axe" / "axe.min.js"
PREFIX = "Page check: "
RULES = {
    "color-contrast": "low_contrast",
    "image-alt": "missing_alt_text",
    "input-image-alt": "missing_alt_text",
    "role-img-alt": "missing_alt_text",
    "frame-title": "accessibility_rule",
    "html-has-lang": "accessibility_rule",
    "document-title": "accessibility_rule",
    "meta-viewport": "accessibility_rule",
}
_RUN = """async (rules) => (await axe.run(document, {runOnly: {type: 'rule', values: rules},
  resultTypes: ['violations']})).violations.map(v => ({rule: v.id, help: v.help,
  where: v.nodes.map(n => String(n.target[0]))}))"""


async def page_checks(urls: list[str], *, allow_private: bool = True,
                      safe_hosts: list[str] | None = None) -> list[dict]:
    """One finding per broken rule, on the first page that breaks it."""
    broken: dict[str, dict] = {}
    source = AXE.read_text(encoding="utf-8")
    async with BrowserSession(allow_private=allow_private) as browser:
        await browser.page.route("**/*", block_remote_writes([]))
        for url in pages_to_probe(urls, safe_hosts):
            if not await robots_allows(url):
                continue
            try:
                answer = await browser.page.goto(url, wait_until="load", timeout=15000)
                if answer and answer.status in WALLED:
                    continue
                await browser.page.wait_for_timeout(1000)
                await browser.page.evaluate(source)  # evaluate is not stopped by the page's CSP
                violations = await browser.page.evaluate(_RUN, list(RULES))
            except PlaywrightError:
                continue
            for v in violations:
                entry = broken.setdefault(v["rule"], {"page": _safe_path(url), "help": v["help"],
                                                      "where": v["where"], "pages": 0})
                entry["pages"] += 1
    return [{
        "category": RULES[rule], "page": e["page"],
        # A selector can quote an address, and an address can carry a token.
        "element": re.sub(r"\?[^\"'\]]*", "", e["where"][0])[:120],
        "description": f"{PREFIX}{e['help']}. {len(e['where'])} on this page"
                       + (f", seen on {e['pages']} pages" if e["pages"] > 1 else "") + ".",
    } for rule, e in broken.items()]
