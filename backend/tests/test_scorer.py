import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "eval"))

from scorer import Bug, Issue, classify, score_site, summarize_planted  # noqa: E402

BUGS = [
    Bug("s-01", "/signup/index.html", "unlabelled_control", ["password", "toggle", "eye", "icon"]),
    Bug("s-02", "/signup/profile.html", "vague_error", ["error", "something went wrong", "password"]),
    Bug("s-03", "/signup/profile.html", "dead_end", ["dead end", "no links"]),
]


def issue(page, category, text, personas=("A",)):
    return Issue(page=page, category=category, element=text, description=text,
                 personas=list(personas))


def test_classification_levels():
    toggle = issue("/signup/", "unlabelled_control", "button with no name near Password toggle")
    assert classify(toggle, BUGS[0]) == "yes"  # index.html and / are the same page
    assert classify(toggle, BUGS[1]) == "no"
    # right page, wrong category, two keywords -> ambiguous
    odd = issue("/signup/profile.html", "dead_end", "error: something went wrong")
    assert classify(odd, BUGS[1]) == "maybe"
    # right category, no keyword, right page -> ambiguous
    vague = issue("/signup/profile.html", "vague_error", "unspecified")
    assert classify(vague, BUGS[1]) == "maybe"


def test_scoring_counts_detected_bugs_false_positives_and_personas():
    issues = [
        issue("/signup/", "unlabelled_control", "icon button near Password", ("A", "B")),
        issue("/signup/profile.html", "vague_error", "Something went wrong error", ("A",)),
        issue("/signup/profile.html", "misleading_label", "Finish is odd", ("B",)),  # not planted
    ]
    s = score_site("signup", BUGS, issues)
    assert sorted(s.detected) == ["s-01", "s-02"]
    assert s.detected["s-01"] == ["A", "B"]
    assert s.true_positive_issues == 2 and len(s.false_positive_issues) == 1

    summary = summarize_planted([s], control_findings=[0, 2])
    assert summary["recall"] == round(2 / 3, 3)
    assert summary["precision"] == round(2 / 5, 3)  # the 2 control-site findings are wrong too
    assert summary["fp_rate"] == 1.0  # (0 + 2) / 2 control runs
    assert summary["per_persona_detection"] == {"A": round(2 / 3, 3), "B": round(1 / 3, 3)}


def test_ambiguous_pairs_are_logged_and_only_count_if_a_judge_agrees():
    maybe = issue("/signup/profile.html", "vague_error", "unspecified")
    without_judge = score_site("signup", BUGS, [maybe])
    assert without_judge.detected == {} and len(without_judge.ambiguous) == 1
    assert without_judge.ambiguous[0]["judge_says_match"] is None

    accepted = score_site("signup", BUGS, [maybe], judge=lambda i, b: True)
    assert list(accepted.detected) == ["s-02"]
    rejected = score_site("signup", BUGS, [maybe], judge=lambda i, b: False)
    assert rejected.detected == {} and rejected.ambiguous[0]["judge_says_match"] is False


def test_one_finding_matches_at_most_one_bug():
    two_bugs = [Bug("a", "/p/", "dead_end", ["dead end"]), Bug("b", "/p/", "dead_end", ["dead end"])]
    s = score_site("p", two_bugs, [issue("/p/", "dead_end", "a dead end")])
    assert len(s.detected) == 1


def test_right_control_for_the_wrong_reason_does_not_count():
    bug = Bug("b", "/p", "misleading_label", ["opt out"], cause_keywords=["enabled"])
    wrong = Issue("/p", "misleading_label", "Opt out", "the page did not change")
    right = Issue("/p", "misleading_label", "Opt out", "the status then said enabled")
    assert classify(wrong, bug) == "maybe"
    assert classify(right, bug) == "yes"


def test_control_site_findings_lower_precision():
    bug = Bug("b", "/p", "vague_error", ["error"])
    score = score_site("s", [bug], [Issue("/p", "vague_error", "error", "error")])
    assert summarize_planted([score], [1])["precision"] == 0.5
