from types import SimpleNamespace

from app.agent.graph import _stored_action
from app.agent.perception import perceive
from app.agent.prober import block_remote_writes, pages_to_probe
from app.analysis.aggregator import _silent_rejection
from app.analysis.charges import late_charges, money_lines
from app.analysis.replay_check import UNCONFIRMED, judge
from app.schemas.actions import FillForm, Type


async def test_a_typed_password_is_never_stored(page):
    await page.set_content('<input aria-label="Secret" type="password"><input aria-label="Name">')
    obs = await perceive(page)
    assert _stored_action(Type(type="type", id=1, text="hunter2"), obs)["text"] == "[hidden]"
    form = FillForm(type="fill_form", fields=[{"id": 1, "text": "hunter2"}, {"id": 2, "text": "Sam"}])
    assert [f["text"] for f in _stored_action(form, obs)["fields"]] == ["[hidden]", "Sam"]


class _Route:
    def __init__(self, method, url):
        self.request, self.did = SimpleNamespace(method=method, url=url), ""

    async def abort(self):
        self.did = "abort"

    async def fallback(self):
        self.did = "allow"


async def test_the_prober_cannot_write_to_another_computer():
    for method, url, did in [("POST", "https://shop.example/x", "abort"),
                             ("GET", "https://shop.example/x", "allow"),
                             ("POST", "http://localhost:8080/x", "allow")]:
        route = _Route(method, url)
        await block_remote_writes([])(route)
        assert route.did == did


def test_the_prober_stays_on_the_site_and_off_addresses_that_act():
    urls = ["https://shop.example/", "https://other.example/a",
            "https://shop.example/basket/add/5", "https://shop.example/about"]
    assert pages_to_probe(urls) == ["https://shop.example/", "https://shop.example/about"]


def _page(url, text):
    return SimpleNamespace(url=url, signals={"money": money_lines(text), "words": []})


def test_other_products_and_money_back_are_not_late_charges():
    first = _page("/", "Lamp $20")
    listing = _page("/more", "Blue mug $12\nRed bowl $15\nVase $9")
    assert late_charges([first, listing], str) == []
    bill = _page("/bill", "Lamp $20\nLoyalty credit -$5\nTotal $15")
    assert late_charges([first, bill], str) == []


def test_a_refusal_explained_in_other_words_is_not_silent():
    record = {"requests": [{"method": "POST", "path": "/join", "status": 409}],
              "text_added": ["That email is already registered"]}
    assert _silent_rejection({"devtools": record}) is None


def test_replay_does_not_judge_what_it_cannot_see():
    seen = [SimpleNamespace(id=1, url="/p", signals={"visual_issues": [1]}, action={}, outcome="ok")]
    assert judge(seen, seen, 1, "/p", "low_contrast") == UNCONFIRMED
