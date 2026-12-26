"""Quick check: the code checks on their own, with no testers and no model."""

from app.agent import netguard
from app.agent.quick import crawl
from app.analysis.report import covered_pages
from app.models import FrictionPoint, Job, PersonaRun, RunStatus, TestRun
from app.worker import claim_job, process_job

HOME = ('<title>A</title><a href="/about.html">About us</a> '
        '<a href="/account/delete">Delete account</a><button></button>')
SITE = {"index.html": HOME, "about.html": "<title>B</title><p>Nothing to press here.</p>"}


async def test_it_walks_plain_links_and_notes_what_has_no_name_or_no_way_out(serve_dir, agent_settings):
    url = serve_dir(SITE)
    pages, found = await crawl(url + "/", agent_settings)
    assert url + "/about.html" in pages
    assert {f["category"] for f in found} == {"unlabelled_control", "dead_end"}


async def test_on_a_site_that_is_not_safe_it_skips_links_that_sound_like_actions(
        serve_dir, agent_settings, monkeypatch):
    monkeypatch.setattr(netguard, "LOCAL_HOSTS", ())
    url = serve_dir(SITE)
    pages, _ = await crawl(url + "/", agent_settings)
    assert pages == [url + "/", url + "/about.html"]


async def test_a_quick_run_finishes_with_findings_and_no_tester_or_model(
        client, db, serve_dir, agent_settings):
    url = serve_dir(SITE)
    project = client.post("/projects", json={"base_url": url + "/", "audience_description": "anyone"}).json()
    body = {"project_id": project["id"], "goal": "look around", "persona_ids": []}
    assert client.post("/test-runs", json=body).status_code == 422  # testers need at least one
    made = client.post("/test-runs", json={**body, "quick": True})
    assert made.status_code == 201
    await process_job(db, claim_job(db), agent_settings)
    run = db.get(TestRun, made.json()["id"])
    db.refresh(run)
    assert run.status == RunStatus.done and db.query(Job).one().status == RunStatus.done
    assert db.query(PersonaRun).count() == 0 and run.total_tokens == 0
    assert {p.category for p in db.query(FrictionPoint)} >= {"unlabelled_control", "dead_end"}
    report = client.get(f"/test-runs/{run.id}/report").json()
    assert report["summary"]["personas"] == 0 and report["friction"]
    assert report["coverage"] == {"pages": ["/", "/about.html", "/account/delete"], "steps": 0}


def test_coverage_lists_each_page_once_and_never_a_query_string():
    visited = ["http://x.test/", "http://x.test/find?email=a@b.c", "http://x.test/find?email=z",
               "about:blank"]
    assert covered_pages(visited) == ["/", "/find"]
