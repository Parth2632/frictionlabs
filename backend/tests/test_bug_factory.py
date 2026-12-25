"""The bug factory: break one thing on a working page, and keep it only if the break shows."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "eval"))

from bug_factory import (  # noqa: E402
    MUTATIONS,
    SITES,
    Bug,
    make,
    publish,
    shows_only_when_broken,
    split,
)

PAGE = "control/index.html"
HTML = (SITES / PAGE).read_text(encoding="utf-8")


def test_the_same_seed_makes_the_same_bug():
    for kind in MUTATIONS:
        assert make(kind, PAGE, 3) == make(kind, PAGE, 3)


async def test_each_break_shows_on_the_broken_copy_and_not_on_the_clean_one(page):
    for kind in ("disabled_button", "hidden_error", "cleared_form"):
        bug = make(kind, PAGE, 1)
        assert bug is not None, kind
        assert await shows_only_when_broken(page, kind, PAGE, HTML, bug.html), kind


async def test_an_unbroken_copy_is_rejected(page):
    for kind in ("disabled_button", "hidden_error", "cleared_form"):
        assert not await shows_only_when_broken(page, kind, PAGE, HTML, HTML), kind


def test_the_answer_key_names_the_page_the_element_and_the_seed():
    key = make("disabled_button", PAGE, 1).key
    assert key["page"] == "/control/index.html" and key["seed"] == 1
    assert key["category"] == "dead_end" and "subscribe" in key["element_keywords"]


def test_every_bug_lands_in_one_fixed_split():
    names = [split("control/index.html", "hidden_error", seed) for seed in range(40)]
    assert set(names) == {"tuning", "unseen"}
    assert names == [split("control/index.html", "hidden_error", seed) for seed in range(40)]


def test_a_published_copy_links_to_itself_and_keeps_the_api(tmp_path):
    html = '<a href="/control/">x</a><script>const api = "/api/control/";</script>'
    bug = Bug(html, make("disabled_button", PAGE, 1).key)
    truth = publish("b1", PAGE, bug, sites=tmp_path / "sites", keys=tmp_path / "keys")
    page = (tmp_path / "sites" / "factory" / "b1" / "index.html").read_text(encoding="utf-8")
    assert '"/factory/b1/"' in page and '"/api/control/"' in page
    assert (tmp_path / "sites" / "factory" / "b1" / "thanks.html").is_file()
    assert truth["start_path"] == "/factory/b1/" and truth["goal"].startswith("Subscribe")
    assert truth["success"]["url_contains"] == "/factory/b1/thanks.html"
    assert truth["bugs"][0]["page"] == "/factory/b1/index.html"
    assert (tmp_path / "keys" / "b1.json").is_file()


def test_a_published_copy_keeps_its_stylesheet(tmp_path):
    import re
    from urllib.parse import urljoin

    for source in ("control/index.html", "shop_honest_a/cart.html"):
        site = source.split("/")[0]
        bug = make("disabled_button", source, 0)
        publish(f"{site}-copy", source, bug, sites=tmp_path, keys=tmp_path / "keys")
        for page in (tmp_path / "factory" / f"{site}-copy").glob("*.html"):
            for link in re.findall(r'(?:href|src)="([^"#]*assets/[^"]*)"', page.read_text(encoding="utf-8")):
                served_at = urljoin(f"http://x/factory/{site}-copy/{page.name}", link)
                assert served_at.startswith("http://x/assets/"), (page.name, link)
