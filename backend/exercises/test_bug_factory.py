"""Failing test for your remove_random_label(). Outside tests/ so the build stays green."""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "eval"))

from bug_factory import remove_random_label  # noqa: E402

HTML = """<form>
<label for="a">Email address</label><input id="a">
<label for="b">First name</label><input id="b">
</form>"""


def test_exactly_one_label_goes_and_the_answer_says_which():
    broken, removed = remove_random_label(HTML, 7)
    assert removed in ("Email address", "First name")
    assert len(re.findall("<label", broken)) == 1 and removed not in broken
    assert broken.count("<input") == 2


def test_the_same_seed_removes_the_same_label():
    assert remove_random_label(HTML, 7) == remove_random_label(HTML, 7)


def test_different_seeds_reach_every_label():
    assert {remove_random_label(HTML, seed)[1] for seed in range(20)} == {"Email address", "First name"}


def test_a_page_without_labels_gives_none():
    assert remove_random_label("<p>nothing here</p>", 1) is None
