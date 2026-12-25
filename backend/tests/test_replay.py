from types import SimpleNamespace

from app.agent.perception import perceive
from app.agent.replay import may_replay, replay, retarget
from app.analysis.replay_check import CONFIRMED, DROPPED, UNCONFIRMED, best, judge, tally
from app.core.config import Settings


def test_replay_is_only_for_local_or_marked_sites():
    assert may_replay("http://localhost:8080/x", [])
    assert not may_replay("https://shop.example/", [])
    assert may_replay("https://shop.example/", ["shop.example"])


async def test_a_recorded_click_is_found_by_name_not_number(page):
    await page.set_content('<a href="#">New</a><button>Save</button>')
    obs = await perceive(page)
    action = retarget({"type": "click", "id": 1}, {"target": {"role": "button", "name": "Save"}},
                      obs)
    assert action.id == 2
    assert retarget({"type": "click", "id": 1}, {"target": {"role": "button", "name": "Gone"}},
                    obs) is None


def _step(n, alerts):
    return SimpleNamespace(id=n, url="http://localhost/p", outcome="ok: x", action={"type": "click"},
                           signals={"alerts": alerts})


def test_a_finding_is_confirmed_dropped_or_unconfirmed():
    original = [_step(1, []), _step(2, ["Invalid input."])]
    same = [_step(1, []), _step(2, ["Invalid input."])]
    other = [_step(1, []), _step(2, [])]
    assert judge(original, same, 2, "/p", "vague_error") == CONFIRMED
    assert judge(original, other, 2, "/p", "vague_error") == DROPPED
    assert judge(original, original[:1], 2, "/p", "vague_error") == UNCONFIRMED
    assert best([DROPPED, CONFIRMED]) == CONFIRMED and best([DROPPED]) == DROPPED


async def test_replaying_on_a_demo_server_that_is_missing_stops_cleanly():
    assert await replay([], "http://localhost:1/", Settings()) == []


def test_a_tally_says_how_many_replays_saw_it_again():
    assert tally([CONFIRMED, CONFIRMED]) == "2/2"
    assert tally([CONFIRMED, DROPPED]) == "1/2"
    assert tally([UNCONFIRMED]) == "0/1"
    assert tally([]) is None
