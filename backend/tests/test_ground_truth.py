"""Guards the answer key for the planted-bug benchmark (see eval/ground_truth_schema.py)."""

import sys
from collections import Counter
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
EVAL_DIR = REPO_ROOT / "eval"
sys.path.insert(0, str(EVAL_DIR))

from ground_truth_schema import (  # noqa: E402
    V1_CATEGORIES,
    bug_ids_in_html,
    check_consistency,
    load_ground_truth,
)

GT_DIR = EVAL_DIR / "ground_truth"
SITES_DIR = EVAL_DIR / "benchmark_sites"


def test_ground_truth_matches_html():
    assert check_consistency(GT_DIR, SITES_DIR) == []


def test_bug_count_is_in_planned_range():
    total = sum(len(gt.bugs) for gt in load_ground_truth(GT_DIR).values() if gt.version == 1
                and not gt.site.startswith("holdout_"))
    assert 15 <= total <= 20  # Phase 0 plan


def test_every_category_is_planted_at_least_twice():
    # One example per category would make per-category recall a coin flip.
    counts = Counter(b.category for gt in load_ground_truth(GT_DIR).values()
                     if gt.version == 1 for b in gt.bugs)
    for category in V1_CATEGORIES:
        assert counts[category] >= 2, category


def test_control_site_has_no_bug_markers():
    assert bug_ids_in_html(SITES_DIR / "control") == {}
    assert load_ground_truth(GT_DIR)["control"].bugs == []


def test_checker_catches_a_missing_marker(tmp_path):
    # The checker itself must fail loudly, or the test above proves nothing.
    (tmp_path / "gt").mkdir()
    (tmp_path / "sites" / "demo").mkdir(parents=True)
    (tmp_path / "sites" / "control").mkdir()
    (tmp_path / "sites" / "demo" / "index.html").write_text("<p>no markers here</p>")
    (tmp_path / "gt" / "control.json").write_text(
        '{"site":"control","start_path":"/","goal":"g","audience":"a",'
        '"success":{"url_contains":"x"},"bugs":[]}'
    )
    (tmp_path / "gt" / "demo.json").write_text(
        '{"site":"demo","start_path":"/","goal":"g","audience":"a","success":{"url_contains":"x"},'
        '"bugs":[{"id":"demo-01","page":"/demo/index.html","element":"e","element_keywords":["e"],'
        '"category":"dead_end","severity":2,"description":"d","trigger":"t"}]}'
    )
    problems = check_consistency(tmp_path / "gt", tmp_path / "sites")
    assert any("demo-01" in p and "no data-bug-id" in p for p in problems)
