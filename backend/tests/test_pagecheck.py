"""axe-core's definite violations become findings; a sound page gets none."""

from app.agent.pagecheck import page_checks

BAD = """<!doctype html><html lang="en"><title>Shop</title><img src="a.png">
<p style="color:#bbb;background:#fff">Delivery takes five days</p>"""
ALSO_BAD = '<!doctype html><html lang="en"><title>More</title><img src="b.png?token=secret">'
GOOD = """<!doctype html><html lang="en"><title>Fine</title><main><img src="a.png" alt="A chair">
<p style="color:#111;background:#fff">Delivery takes five days</p></main>"""


async def test_definite_violations_are_reported_once_per_rule(serve_dir):
    site = serve_dir({"bad.html": BAD, "also.html": ALSO_BAD, "good.html": GOOD})
    found = await page_checks([f"{site}/bad.html", f"{site}/also.html"])
    assert sorted(f["category"] for f in found) == ["low_contrast", "missing_alt_text"]
    alt = next(f for f in found if f["category"] == "missing_alt_text")
    assert alt["page"] == "/bad.html" and "2 pages" in alt["description"]
    assert "secret" not in str(found)
    assert await page_checks([f"{site}/good.html"]) == []
