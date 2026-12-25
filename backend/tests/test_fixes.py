from app.analysis.aggregator import BASE_SEVERITY
from app.analysis.fixes import suggested_fix
from app.analysis.report import render_markdown


def test_every_reported_category_has_its_own_fix():
    fixes = [suggested_fix(category) for category in BASE_SEVERITY]
    assert all(fixes)
    assert len(set(fixes)) == len(fixes)


def test_unknown_category_has_no_fix():
    assert suggested_fix("something_new") is None


def test_markdown_report_shows_the_fix():
    report = {
        "url": "u", "goal": "g", "model": "m", "strategy": "s", "total_tokens": 0,
        "summary": {"completed": 0, "personas": 1, "completion_rate": 0.0, "avg_steps": 0.0,
                    "friction_points": 1},
        "personas": [],
        "friction": [{"severity": 3, "category": "data_loss", "page": "/", "element": "e",
                      "description": "d", "persona_hits": 1, "personas": ["A"], "audience_note": "",
                      "evidence": [], "fix": suggested_fix("data_loss")}],
    }
    assert f"- **Suggested fix:** {suggested_fix('data_loss')}" in render_markdown(report)
