"""Tiny text helpers shared by perception (which stores word sets) and the friction detectors."""

import re

_EMAIL_OR_URL = re.compile(r"\S+@\S+|https?://\S+")
_WORD = re.compile(r"[a-z]{3,}")

# Words that appear in nearly every error message and say nothing about WHAT is wrong.
GENERIC = frozenset(
    """please enter choose select provide fill complete required valid invalid must need needs
    your you the and for with that this are was were has have not can cannot error errors input
    something went wrong try again failed failure problem unable oops field fields correct check
    example the least more one all any like such sorry review right isn doesn wasn don couldn aren""".split()
)


def words(text: str) -> set[str]:
    return set(_WORD.findall(_EMAIL_OR_URL.sub(" ", text.lower())))


def key_words(message: str) -> set[str]:
    """The content words of an error message: what it claims is wrong or missing."""
    return words(message) - GENERIC
