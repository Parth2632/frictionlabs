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
