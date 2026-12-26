"""Bug factory: take a working page, break exactly one thing, and write down what was broken.

A broken copy is kept only if code can see the break on it and cannot see it on the untouched
page. Same page, kind and seed always give the same bug.

    python eval/bug_factory.py 5        # try seeds 0-4 on every source page
"""

import asyncio
import hashlib
import json
import random
import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Page, async_playwright

ROOT = Path(__file__).resolve().parent
SITES = ROOT / "benchmark_sites"
OUT = ROOT / "factory"  # the answer keys
HOST = "http://factory.test/"
# Working pages with a form. They were all seen during development; only new sites are blind.
SOURCES = ["control/index.html", "net_events_clean/register.html", "net_repairs_clean/book.html",
           "shop_honest_a/index.html", "shop_honest_a/cart.html", "shop_honest_b/index.html",
           "shop_honest_b/details.html"]

_SUBMIT = re.compile(r'<button([^>]*type="submit"[^>]*)>(.*?)</button>', re.DOTALL)
_HIDE_ERRORS = "<style>[role=alert]{display:none !important}</style>"
# Runs after the page's own handler: if the page is showing an error, wipe what was typed.
_CLEAR_ON_ERROR = """<script>document.addEventListener('submit', e => setTimeout(() => {
  const shown = [...document.querySelectorAll('[role=alert]')].some(a => a.innerText.trim());
  if (shown) e.target.reset();
}))</script>"""

_LABEL = re.compile(r"<label\b[^>]*>(.*?)</label>", re.DOTALL)


@dataclass(frozen=True)
class Bug:
    html: str
    key: dict  # the answer: page, kind, category, element, seed


def remove_random_label(html: str, seed: int) -> tuple[str, str] | None:
    """Remove one <label>, chosen by the seed. Returns the broken page and the label's words, or
    None if the page has no label."""
    labels = list(_LABEL.finditer(html))
    if not labels:
        return None
    label = random.Random(seed).choice(labels)
    text = " ".join(re.sub(r"<[^>]+>", " ", label[1]).split())
    return html[: label.start()] + html[label.end():], text


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z]+", re.sub(r"<[^>]+>", " ", text).lower())


def _disabled_button(html: str, rng: random.Random):
    buttons = list(_SUBMIT.finditer(html))
    if not buttons:
        return None
    match = rng.choice(buttons)
    broken = html[: match.start()] + "<button disabled" + html[match.start() + len("<button"):]
    return broken, "dead_end", match.group(2)


def _missing_label(html: str, rng: random.Random):
    removed = remove_random_label(html, rng.randrange(1 << 30))
    if removed is None:
        return None
    return removed[0], "unlabelled_control", removed[1]


def _inject(html: str, extra: str, category: str):
    button = _SUBMIT.search(html)
    if not button or "</body>" not in html:
        return None
    return html.replace("</body>", extra + "</body>"), category, button.group(2)


MUTATIONS = {
    "disabled_button": _disabled_button,
    "missing_label": _missing_label,
    "hidden_error": lambda html, rng: _inject(html, _HIDE_ERRORS, "vague_error"),
    "cleared_form": lambda html, rng: _inject(html, _CLEAR_ON_ERROR, "data_loss"),
}


def make(kind: str, page: str, seed: int) -> Bug | None:
    html = (SITES / page).read_text(encoding="utf-8")
    result = MUTATIONS[kind](html, random.Random(seed))
    if result is None:
        return None
    broken, category, element = result
    words = _words(element)
    return Bug(broken, {"page": "/" + page, "kind": kind, "category": category, "seed": seed,
                        "element": " ".join(words), "element_keywords": words or ["button"]})


def split(page: str, kind: str, seed: int) -> str:
    """Half to tune on, half to keep unseen. Decided by a hash, so nobody picks."""
    digest = hashlib.sha256(f"{page}|{kind}|{seed}".encode()).digest()
    return "tuning" if digest[0] % 2 == 0 else "unseen"


async def _symptom(page: Page, kind: str) -> bool:
    """Is the sign of this kind of bug there, after using the form the way that triggers it?"""
    button = page.locator("button[type=submit]").first
    if kind == "disabled_button":
        return await button.is_disabled()
    if kind == "missing_label":  # a field that nothing names
        return await page.evaluate("""() => [...document.querySelectorAll(
            'input:not([type=hidden]),select,textarea')]
            .some(e => !e.labels.length && !e.getAttribute('aria-label') && !e.getAttribute('aria-labelledby')
                       && !e.title && !e.placeholder)""")
    field = page.locator("input:not([type=checkbox]):not([type=radio]):visible").first
    if kind == "cleared_form":
        if not await field.count():
            return False
        await field.fill("x")  # enough to be rejected, and something that can be lost
    await button.click(timeout=2000)
    await page.wait_for_timeout(300)
    if kind == "hidden_error":
        alerts = page.locator("[role=alert]:visible")
        return not any(text.strip() for text in await alerts.all_inner_texts())
    return await field.input_value(timeout=1000) == ""


async def _observe(page: Page, kind: str, path: str, html: str) -> bool | None:
    async def serve(route):
        name = route.request.url.removeprefix(HOST).split("?")[0]
        if name == path:
            await route.fulfill(body=html, content_type="text/html")
        elif (SITES / name).is_file():
            await route.fulfill(path=SITES / name)
        else:
            await route.fulfill(status=404, body="")

    await page.route(HOST + "**", serve)
    try:
        await page.goto(HOST + path)
        return await _symptom(page, kind)
    except PlaywrightError:  # the page cannot be used this way, so it proves nothing
        return None
    finally:
        await page.unroute(HOST + "**")


async def shows_only_when_broken(page: Page, kind: str, path: str, clean: str, broken: str) -> bool:
    return (await _observe(page, kind, path, clean) is False
            and await _observe(page, kind, path, broken) is True)


def publish(bug_id: str, source: str, bug: Bug, sites: Path = SITES, keys: Path = OUT) -> dict:
    """A servable copy of the whole site with the one broken page, and its answer key."""
    site, page = source.split("/", 1)
    clean = json.loads((ROOT / "ground_truth" / f"{site}.json").read_text(encoding="utf-8"))

    def moved(text: str) -> str:  # point links at the copy; the fake API stays where it is
        text = text.replace('"../assets/', '"/assets/')  # the copy sits one folder deeper
        return re.sub(rf"(?<!/api)/{site}/", f"/factory/{bug_id}/", text)

    folder = sites / "factory" / bug_id
    shutil.copytree(SITES / site, folder, dirs_exist_ok=True)
    for path in folder.glob("*.html"):
        html = bug.html if path.name == page else path.read_text(encoding="utf-8")
        path.write_text(moved(html), encoding="utf-8")
    truth = json.loads(moved(json.dumps(clean)))
    truth["site"] = bug_id
    truth["bugs"] = [{
        "id": f"{bug_id}-01", "page": f"/factory/{bug_id}/{page}", "element": bug.key["element"],
        "element_keywords": bug.key["element_keywords"], "category": bug.key["category"],
        "severity": 3, "description": f"{bug.key['kind']} on {bug.key['element']}",
    }]
    keys.mkdir(parents=True, exist_ok=True)
    (keys / f"{bug_id}.json").write_text(json.dumps(truth, indent=2), encoding="utf-8")
    return truth


async def build(seeds: int) -> list[dict]:
    """Every proven bug, published under benchmark_sites/factory/ with its key in eval/factory/."""
    keys, seen = [], set()
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await browser.new_page()
        for source in SOURCES:
            clean = (SITES / source).read_text(encoding="utf-8")
            for kind in MUTATIONS:
                for seed in range(seeds):
                    bug = make(kind, source, seed)
                    if bug is None or (source, bug.html) in seen:
                        continue  # nothing to break here, or an earlier seed already made it
                    seen.add((source, bug.html))
                    if not await shows_only_when_broken(page, kind, source, clean, bug.html):
                        continue
                    name = f"{source.removesuffix('.html').replace('/', '-')}-{kind}-{seed}"
                    publish(name, source, bug)
                    keys.append(bug.key | {"id": name, "split": split(source, kind, seed)})
        await browser.close()
    if keys:
        (OUT / "keys.json").write_text(json.dumps(keys, indent=2), encoding="utf-8")
    return keys


if __name__ == "__main__":
    made = asyncio.run(build(int(sys.argv[1]) if len(sys.argv) > 1 else 3))
    for key in made:
        print(f"{key['split']:7} {key['category']:12} {key['id']}")
    print(f"{len(made)} proven bugs")
