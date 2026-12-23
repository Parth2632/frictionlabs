from types import SimpleNamespace as NS

from app.analysis.report import _judged_by_model, stuck_note


def _step(url, kind, name):
    return NS(url=url, action={"type": kind}, signals={"target": {"name": name}})


def test_stuck_note_names_the_page_and_the_repeated_action():
    steps = [_step("http://x/signup/", "click", "Create")] + [
        _step("http://x/signup/profile.html", "click", "Finish")
    ] * 3
    assert stuck_note(steps) == 'Stopped on /signup/profile.html after clicking "Finish" 3 times.'
    assert stuck_note(steps[:1]) == "Stopped on /signup/."
    assert stuck_note([]) == "Stopped before taking a step."


def test_only_model_opinions_are_marked_for_checking():
    proof = [{"outcome": "failed: It is covered by another element: div"}]
    assert _judged_by_model("misleading_label", [])
    assert not _judged_by_model("vague_error", [])
    assert not _judged_by_model("obscured_element", proof)
    assert _judged_by_model("obscured_element", [{"outcome": "ok: Clicked [1]."}])
