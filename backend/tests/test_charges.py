from types import SimpleNamespace

from app.analysis.charges import late_charges, money_lines


def step(url, text, *, words=()):
    return SimpleNamespace(url=url, signals={"money": money_lines(text), "words": list(words),
                                             "text_excerpt": text[:300]})


def labels(*steps):
    return [label for _, label, _ in late_charges(list(steps), lambda url: url)]


def test_amounts_are_read_from_rows_and_from_two_columns():
    assert money_lines("Cinema seat ₹250\nConvenience fee\n₹35.00\nShipping: 4,50 kr") == [
        ["Cinema seat", "₹250"], ["Convenience fee", "₹35.00"], ["Shipping", "4,50 kr"]]


def test_a_fee_that_first_appears_on_the_summary_is_flagged():
    assert labels(step("/item", "Cinema seat ₹250"),
                  step("/summary", "Cinema seat ₹250\nConvenience fee ₹35\nTotal ₹285")
                  ) == ["Convenience fee"]


def test_a_charge_announced_earlier_is_not_flagged():
    assert labels(step("/item", "Lamp $20\nDelivery and tax are added at the end."),
                  step("/summary", "Lamp $20\nShipping $4\nVAT (8%) $1.60\nTotal $25.60")) == []


def test_totals_discounts_optional_extras_and_a_first_page_charge_are_not_flagged():
    first = step("/item", "Lamp $20\nHandling fee $2")
    assert labels(first) == []
    assert labels(first, step("/cart", "Handling fee $2\nSubtotal $22\nYou save $3\n"
                                       "Optional gift wrap $1\nOrder total $22")) == []
