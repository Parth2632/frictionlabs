"""A measured fault is not the model's opinion, and nobody was "hit" by a page check."""

from app.analysis.report import _found_by, _judged_by_model


def test_a_measured_contrast_fault_is_not_a_model_judgement():
    assert not _judged_by_model("low_contrast", [], "Page check: contrast.")
    assert _judged_by_model("low_contrast", [], "The text looks faint.")


def test_findings_without_a_persona_say_where_they_came_from():
    assert _found_by({"persona_hits": 0, "description": "Page check: x"}, 2) == "Found by a page check"
    assert _found_by({"persona_hits": 0, "description": "Found by probe: x"}, 2) == "Found by the prober"
    assert _found_by({"persona_hits": 1, "personas": ["Dev"], "audience_note": "",
                      "description": "x"}, 2) == "Hit by 1 of 2:** Dev"
