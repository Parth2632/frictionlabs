"""One broken script is one report, and a nameless control with no text nearby says so plainly."""

from types import SimpleNamespace

from app.agent.devtools import SCRIPT_ERROR
from app.analysis.aggregator import UNLABELLED, detect
from app.analysis.probe_checks import probe_findings


def _record(page, control, text):
    return {"probe": "navigate", "page": page, "control": control, "after": None,
            "errors": [{"kind": SCRIPT_ERROR, "text": text}]}


def test_the_same_script_error_behind_many_links_is_one_report():
    said = "Refused to execute script from 'https://a.example/x.js'"
    records = [_record("/a", 'link "Home"', said), _record("/a", 'link "News"', said),
               _record("/b", 'link "Home"', said), _record("/b", 'link "Home"', "y is not defined")]
    assert len(probe_findings(records)) == 2
    # One a persona already reported is not reported again.
    assert [f["element"] for f in probe_findings(records, already=[f"The page raised: {said}"])] == [
        'link "Home"']


def test_no_nearby_text_is_not_shown_as_a_place():
    step = SimpleNamespace(id=1, idx=0, url="http://localhost/", action={"type": "wait"},
                           outcome="ok", signals={"unnamed": [{"role": "link", "context": ""}]})
    [found] = [f for f in detect(0, [step]) if f.category == UNLABELLED]
    assert "unknown position" not in found.element + found.description


def test_polite_filler_words_name_nothing():
    said = "Sorry, something isn't right. Please review and try again."
    record = {"probe": "submit_empty", "page": "/a", "control": 'button "Save"', "errors": [],
              "change": {}, "before": {"url": "u", "lines": [], "names": []},
              "after": {"url": "u", "lines": [said], "invalid": 0}}
    assert [f["category"] for f in probe_findings([record])] == ["vague_error"]


def test_a_dead_end_is_filed_on_the_page_that_is_dead():
    record = {"probe": "navigate", "page": "/start", "control": 'link "More"', "errors": [],
              "before": {"url": "http://localhost/start", "lines": ["a"]},
              "after": {"url": "http://localhost/end", "lines": ["b"], "controls": 0}}
    assert [(f["category"], f["page"]) for f in probe_findings([record])] == [("dead_end", "/end")]


def test_what_a_tester_already_reported_is_not_said_twice():
    record = {"probe": "navigate", "page": "/a", "control": 'link "Back"', "errors": [],
              "typed": True, "before": {"url": "u/a", "lines": ["a"], "values": {"Name": "Probe text"}},
              "after": {"url": "u/b", "lines": []},
              "back": {"url": "u/a", "lines": [], "values": {"Name": ""}}}
    assert len(probe_findings([record])) == 1
    assert probe_findings([record], reported=[("/a", "data_loss", 'link "Back"')]) == []
