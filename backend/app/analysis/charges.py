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
_BILL = re.compile(r"total|amount (?:due|payable)|to pay|you pay", re.IGNORECASE)
_OPTIONAL = re.compile(r"optional|\badd\b|\btip\b|donat|upgrade|if you", re.IGNORECASE)
# Words that do not say which charge it is.
_FILLER = {"fee", "fees", "charge", "charges", "cost", "costs", "the", "and", "for", "per", "a",
           "an", "of", "on", "to", "amount", "incl", "including"}
_SAME = ({"tax", "taxes", "vat", "gst"}, {"delivery", "shipping", "postage"})


def money_lines(text: str, offers: tuple[str, ...] = ()) -> list[list[str]]:
    """[label, amount] for every line with an amount. When the amount stands alone, as in a
    two-column row, its label is the line before.

    offers: names of unticked boxes and unchosen radio buttons. Their prices are offers the
    visitor has not taken, not charges."""
    plain = [" ".join(MONEY.sub(" ", o).split()).lower().strip(" :-–—+()") for o in offers]
    found, previous = [], ""
    for line in (s.strip() for s in text.split("\n")):
        # The last amount is what the line comes to, as in "2 x $5 = $10".
        match = next(reversed(list(MONEY.finditer(line))), None)
        if match:
            label = MONEY.sub(" ", line).strip(" :-–—−+()\t")
            amount = match.group(0)
            if re.search(r"(?:^|\s)[-−]$", line[:match.start()]):  # "-$5" is money back
                amount = "-" + amount
            if not re.search(r"[A-Za-z]{2}", label):
                label = previous
            label = " ".join(label.split())
            if not any(o and (label.lower() in o or o in label.lower()) for o in plain):
                found.append([label[:80], amount])
        previous = "" if match else line
    return found


def _value(amount: str) -> float:
    number = re.search(_NUMBER, amount).group(0)
    number = re.sub(r",(\d{2})$", r".\1", number)  # 4,50 is four and a half
    value = float(number.replace(",", ""))
    return -value if amount.startswith("-") else value


def totals(money: list[list[str]], known: set[float]) -> set[int]:
    """Lines that are totals however they are worded: they add up the lines above them, they are
    the last and by far the largest of three or more, or they repeat a total (`known`, which
    this adds to, so a confirmation page that only repeats the total is recognised)."""
    found: set[int] = set()
    above: list[float] = []
    values = [_value(amount) for _, amount in money]
    for i, ((label, _), value) in enumerate(zip(money, values, strict=True)):
        adds_up = len(above) > 1 and abs(sum(above) - value) < 0.01
        biggest_last = i == len(values) - 1 and i > 1 and value > max(values[:i])
        if adds_up or biggest_last or round(value, 2) in known:
            found.add(i)
            known.add(round(value, 2))
        elif not _TOTALS.search(label):
            above.append(value)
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
    known_totals: set[float] = set()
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
        summed = totals(money, known_totals)
        # Only where a bill is being added up: a list of other products is not one.
        billed = summed or any(_BILL.search(label) for label, _ in money)
        if billed and priced_pages - {page}:
            for n, (label, amount) in enumerate(money):
                key = _key(label)
                if (n in summed or not key or _TOTALS.search(label) or _OPTIONAL.search(label)
                        or not re.search(r"[1-9]", amount) or amount.startswith("-")
                        or _announced(key, seen) or label.lower() in reported):
                    continue
                reported.add(label.lower())
                found.append((i, label, amount))
        read = {_stem(w) for w in sig.get("words", []) + sig.get("money_words", [])} | {
            _stem(w) for w in words(sig.get("text_excerpt", ""))}
        read |= {w for label, _ in money for w in _key(label)}
        pending = (page, pending[1] | read, pending[2] or bool(money))
    return found
