"""Two holes found on 26 Dec 2026: the API answered to any host name, so a web page could reach it
by DNS rebinding, and saved addresses kept their query strings, which can hold session tokens."""

import re

import pytest
from fastapi.testclient import TestClient

from app.core.redact import real_url, scrub
from app.main import app


@pytest.mark.parametrize("host", ["evil.example", "evil.example:8000", "localhost.evil.example"])
def test_a_foreign_host_name_is_refused(host):
    assert TestClient(app).get("/config", headers={"Host": host}).status_code == 400


@pytest.mark.parametrize("host", ["localhost:8000", "127.0.0.1:8000", "localhost"])
def test_this_computer_is_still_answered(host):
    assert TestClient(app).get("/config", headers={"Host": host}).status_code == 200


def test_query_values_are_not_kept_but_different_addresses_stay_different():
    one, two = scrub("https://a.example/p?sid=SECRET1"), scrub("https://a.example/p?sid=SECRET2")
    assert "SECRET" not in one + two and one != two
    assert re.fullmatch(r"https://a\.example/p\?h=[0-9a-f]{8}", one)
    assert scrub("https://a.example/p?sid=SECRET1") == one and scrub(one) == one
    assert real_url(one) == "https://a.example/p?sid=SECRET1"
    assert real_url("https://a.example/p?h=00000000") == "https://a.example/p"  # from another process


def test_addresses_inside_text_and_data_are_scrubbed_and_plain_questions_are_left():
    data = {"error": "GET https://x.example/a?key=SECRET failed", "links": ["/s?q=SECRET"],
            "back": "https://x.example/#access_token=SECRET", "n": 3}
    assert "SECRET" not in str(scrub(data)) and scrub(data)["n"] == 3
    for plain in ("Forgot your password? Reset it.", "Are you sure?", "https://x.example/#/cart", "a ? b"):
        assert scrub(plain) == plain


def test_nothing_reaches_the_database_with_a_query_string(db):
    from app.models import FrictionPoint, Project, RunStatus, TestRun

    project = Project(name="p", base_url="http://x.example/", audience_description="people")
    db.add(project)
    db.flush()
    run = TestRun(project_id=project.id, goal="g", model="m", prompt_strategy="persona_rules",
                  status=RunStatus.done)
    db.add(run)
    db.flush()
    point = FrictionPoint(test_run_id=run.id, page_url="/p?sid=SECRET", element_desc="x", category="dead_end",
                          severity=2, description="see http://x.example/p?sid=SECRET", persona_hits=0,
                          evidence_step_ids=[])
    db.add(point)
    db.flush()
    db.refresh(point)
    assert "SECRET" not in point.page_url + point.description
