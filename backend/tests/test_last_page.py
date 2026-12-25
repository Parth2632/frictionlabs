from types import SimpleNamespace

from app.agent.runner import record_last_page
from app.analysis.aggregator import VAGUE_ERROR, detect


def _deps(page, saved):
    return SimpleNamespace(page=page, screenshot_dir=None, save_step=saved.append,
                           drain_errors=list)


def _state(kind, reason="budget_exceeded"):
    return {"decision": SimpleNamespace(action=SimpleNamespace(type=kind)), "step_count": 3,
            "done_reason": reason}


async def test_an_error_caused_by_the_last_click_is_seen(page):
    await page.set_content('<p role="alert">Something went wrong. Please try again.</p>')
    saved = []
    await record_last_page(_deps(page, saved), _state("click"))
    step = saved[0]
    assert step.action == {"type": "end"} and step.idx == 3
    step_row = SimpleNamespace(id=1, **step.__dict__)
    assert VAGUE_ERROR in {f.category for f in detect(1, [step_row])}


async def test_nothing_is_added_when_the_last_move_changed_nothing(page):
    saved = []
    await record_last_page(_deps(page, saved), _state("done", "done"))
    await record_last_page(_deps(page, saved), _state("click", "blocked"))
    assert saved == []
