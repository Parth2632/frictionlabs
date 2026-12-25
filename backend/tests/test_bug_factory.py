"""The bug factory: break one thing on a working page, and keep it only if the break shows."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "eval"))

from bug_factory import MUTATIONS, SITES, make, shows_only_when_broken, split  # noqa: E402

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
