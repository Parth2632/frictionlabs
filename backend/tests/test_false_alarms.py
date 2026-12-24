from types import SimpleNamespace

from app.agent.perception import perceive
from app.analysis.analyst import _did_click, _is_download, _link_kept_its_promise


async def test_names_given_in_less_common_ways_are_found(page):
    await page.set_content(
        '<main><a href="#"><span aria-label="iPad Pro" '
        'style="display:block;width:40px;height:20px"></span></a>'
        '<button><svg width="20" height="20"><title>Search</title></svg></button>'
        '<button style="width:20px;height:20px"></button></main>')
    assert [e.name for e in (await perceive(page)).elements] == ["iPad Pro", "Search", ""]


def _step(url, name="", role="link", title=""):
    return SimpleNamespace(url=url, signals={"target": {"name": name, "role": role}, "title": title})


def test_a_link_that_led_where_it_said_is_not_misleading():
    click = _step("https://x.test/ipad/", "Compare iPad models")
    assert _link_kept_its_promise(click, _step("https://x.test/ipad/compare/",
                                               title="iPad - Compare Models"))
    assert not _link_kept_its_promise(click, _step("https://x.test/signup/", title="Create account"))
    # staying on the same page, or a button, is left to the model
    assert not _link_kept_its_promise(click, _step("https://x.test/ipad/", title="Compare iPad models"))
    save = _step("https://x.test/cart", "Save for later", role="button")
    assert not _link_kept_its_promise(save, _step("https://x.test/saved", title="Saved for later"))


def test_downloads_are_not_judged():
    assert _is_download(_step("https://x.test/", "Download Python 3"))


async def test_hidden_mouse_only_duplicates_are_not_listed(page):
    await page.set_content(
        '<main><a href="#" aria-hidden="true" tabindex="-1" style="display:block;height:20px"></a>'
        '<a href="#">iPad</a></main>')
    assert [e.name for e in (await perceive(page)).elements] == ["iPad"]


def test_only_clicks_that_happened_are_judged():
    def step(kind, outcome):
        return SimpleNamespace(action={"type": kind}, outcome=outcome)

    assert _did_click(step("click", "ok: Clicked [3]."))
    assert not _did_click(step("click", "failed: The browser could not do that"))
    assert not _did_click(step("go_back", "ok: Went back."))


def test_a_link_to_the_page_you_are_on_is_not_misleading():
    def step(url, name, title):
        return SimpleNamespace(url=url, signals={"title": title, "words": ["gift", "options"],
                                                 "target": {"role": "link", "name": name}})

    here = "http://x.test/tools/install"
    assert _link_kept_its_promise(step(here, "Install", "Install Rust"),
                                  step(here, "", "Install Rust"))
    # A link that goes nowhere is still caught: its words are only in the page body.
    assert not _link_kept_its_promise(step(here, "Gift options", "Cart"), step(here, "", "Cart"))
