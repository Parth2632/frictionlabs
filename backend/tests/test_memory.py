from app.agent.memory import Memory
from app.agent.perception import Observation


def obs(url="http://x/", text="t"):
    return Observation(url=url, title="T", headings=[], alerts=[], text=text, elements=[])


def test_repeating_the_same_action_is_detected():
    m = Memory()
    for i in range(3):
        m.observe(obs(text=f"page {i}"))  # page keeps changing, so only repetition triggers
        m.record(i, "http://x/", 'click button "Save"', True, "Clicked")
    assert "repeated the same action" in m.stuck_reason()


def test_a_page_that_never_changes_is_detected():
    m = Memory()
    for i in range(5):
        m.observe(obs())  # identical page every time
        m.record(i, "http://x/", f"scroll attempt {i}", True, "ok")  # different actions
    assert "changed nothing" in m.stuck_reason()


def test_repeated_failures_are_detected():
    m = Memory()
    for i in range(3):
        m.observe(obs(text=str(i)))
        m.record(i, "http://x/", f"click {i}", False, "no such element")
    assert "failed" in m.stuck_reason()


def test_progress_is_not_stuck():
    m = Memory()
    for i in range(6):
        m.observe(obs(text=str(i)))
        m.record(i, "http://x/", f"action {i}", True, "ok")
    assert m.stuck_reason() is None


def test_clear_stuck_forgets_old_history_for_detection():
    m = Memory()
    for i in range(3):
        m.observe(obs(text=str(i)))
        m.record(i, "http://x/", "click button", True, "ok")
    assert m.stuck_reason()
    m.clear_stuck()
    assert m.stuck_reason() is None  # a fresh plan gets a fresh chance


def test_summary_mentions_effects():
    m = Memory()
    m.observe(obs())
    m.record(0, "http://x/", "click button", True, "Clicked")
    m.observe(obs())  # same page again
    assert "nothing visibly changed" in m.summary()
