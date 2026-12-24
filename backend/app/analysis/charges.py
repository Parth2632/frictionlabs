"""Mandatory charges that show up late. Reads only the money lines stored with each step.

A charge is "late" when a price was already shown on an earlier page and nothing on any earlier
page said this charge was coming. These are possible issues for a person to check, not rulings.
"""

import re

from app.analysis.textutil import words

_NUMBER = r"\d[\d,]*(?:\.\d{1,2})?"
_CURRENCY = r"(?:[$€£¥₹₩₺₽₪฿]|\b(?:Rs\.?|INR|USD|EUR|GBP|AUD|CAD|SGD|AED|CHF|JPY|KSh|ZAR)(?![A-Za-z]))"
_SUFFIX = r"(?:€|\b(?:kr|zł|INR|USD|EUR|GBP|CHF|AED)\b)"
MONEY = re.compile(rf"(?:{_CURRENCY}\s?{_NUMBER})|(?:\b{_NUMBER}\s?{_SUFFIX})")
_TOTALS = re.compile(r"total|amount (?:due|payable)|to pay|you pay|you save|saving|discount|"
                     r"balance|refund|price|off\b", re.IGNORECASE)
_OPTIONAL = re.compile(r"optional|\badd\b|\btip\b|donat|upgrade|if you", re.IGNORECASE)
# Words that do not say which charge it is.
_FILLER = {"fee", "fees", "charge", "charges", "cost", "costs", "the", "and", "for", "per", "a",
           "an", "of", "on", "to", "amount", "incl", "including"}
_SAME = ({"tax", "taxes", "vat", "gst"}, {"delivery", "shipping", "postage"})


def money_lines(text: str) -> list[list[str]]:
    """[label, amount] for every line with an amount. When the amount stands alone, as in a
    two-column row, its label is the line before."""
    found, previous = [], ""
    for line in (s.strip() for s in text.split("\n")):
        match = MONEY.search(line)
        if match:
            label = MONEY.sub(" ", line).strip(" :-–—+()\t")
            if not re.search(r"[A-Za-z]{2}", label):
                label = previous
            found.append([" ".join(label.split())[:80], match.group(0)])
        previous = "" if match else line
    return found


def _stem(word: str) -> str:
    return word[:-1] if len(word) > 3 and word.endswith("s") else word


def _key(label: str) -> set[str]:
    named = {w for w in words(re.sub(r"\(.*?\)|\d+%?", " ", label)) if len(w) > 1}
    return {_stem(w) for w in named - _FILLER} or {_stem(w) for w in named}


def _announced(key: set[str], seen: set[str]) -> bool:
    for group in _SAME:
        if key & {_stem(w) for w in group} and seen & {_stem(w) for w in group}:
            return True
    return key <= seen


def late_charges(steps: list, page_of) -> list[tuple[int, str, str]]:
    """(step index, charge label, amount) for each charge that first appears late."""
    seen: set[str] = set()
    priced_pages: set[str] = set()
    reported: set[str] = set()
    found = []
    pending: tuple[str, set[str], bool] = ("", set(), False)  # the page being read
    for i, step in enumerate(steps):
        sig = step.signals or {}
        page = page_of(step.url)
        if page != pending[0]:
            seen |= pending[1]
            if pending[2]:
                priced_pages.add(pending[0])
            pending = (page, set(), False)
        money = sig.get("money", [])
        if priced_pages - {page}:
            for label, amount in money:
                key = _key(label)
                if (not key or _TOTALS.search(label) or _OPTIONAL.search(label)
                        or not re.search(r"[1-9]", amount) or "-" + amount in label
                        or _announced(key, seen) or label.lower() in reported):
                    continue
                reported.add(label.lower())
                found.append((i, label, amount))
        read = {_stem(w) for w in sig.get("words", [])} | {
            _stem(w) for w in words(sig.get("text_excerpt", ""))}
        pending = (page, pending[1] | read, pending[2] or bool(money))
    return found
