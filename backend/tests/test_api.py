import json

from app.core.urlcheck import check_target_url
from app.models import EvalResult, EvalSuite, Job, PersonaRun, RunStatus, Step
from app.personas.presets import PRESETS

PROJECT = {"base_url": "http://localhost:8080/signup/", "audience_description": "college students"}


def make_project(client):
    return client.post("/projects", json=PROJECT).json()


def test_project_roundtrip_and_validation(client):
    r = client.post("/projects", json=PROJECT)
    assert r.status_code == 201 and r.json()["name"] == "localhost:8080"
    pid = r.json()["id"]
    assert client.get(f"/projects/{pid}").json()["audience_description"] == "college students"
    assert client.get("/projects/99999").status_code == 404
    assert client.post("/projects", json={"base_url": "ftp://x", "audience_description": "abc"}
                       ).status_code == 422
    assert client.post("/projects", json={"base_url": "http://x.com"}).status_code == 422


def test_private_targets_are_rejected_when_not_allowed():
    assert check_target_url("http://localhost:8080", allow_private=True) is None
    assert "public internet" in check_target_url("http://127.0.0.1/", allow_private=False)
    assert "public internet" in check_target_url("http://169.254.169.254/latest", allow_private=False)
    assert "http" in check_target_url("file:///etc/passwd", allow_private=True)


def test_presets_listed_and_shared_into_every_project(client):
    presets = client.get("/personas/presets").json()
    assert {p["name"] for p in presets} == {s.name for s in PRESETS.values()}
    pid = make_project(client)["id"]
    listed = client.get(f"/projects/{pid}/personas").json()
    assert {p["source"] for p in listed} == {"preset"}


def test_generate_edit_and_preset_protection(client, monkeypatch):
    from app.api import projects as mod
    from app.personas.generator import GeneratedPersonas
    from tests.test_personas import spec

    async def fake_generate(llm, audience, count):
        assert audience == "college students"
        return GeneratedPersonas(personas=[spec("A"), spec("B"), spec("C")]).personas

    class FakeClient:
        def __init__(self, settings):
            pass

        async def aclose(self):
            pass

    monkeypatch.setattr(mod, "generate_personas", fake_generate)
    monkeypatch.setattr(mod, "LLMClient", FakeClient)
    pid = make_project(client)["id"]
    made = client.post(f"/projects/{pid}/personas/generate", json={"count": 3}).json()
    assert [p["name"] for p in made] == ["A", "B", "C"]

    edited = client.put(f"/personas/{made[0]['id']}", json={
        "name": "Aisha", "traits": {**made[0]["traits"], "patience": 5}})
    assert edited.status_code == 200 and edited.json()["traits"]["patience"] == 5
    bad = client.put(f"/personas/{made[0]['id']}", json={
        "name": "X", "traits": {**made[0]["traits"], "patience": 99}})
    assert bad.status_code == 422
    preset = client.get("/personas/presets").json()[0]
    assert client.put(f"/personas/{preset['id']}", json={
        "name": "X", "traits": preset["traits"]}).status_code == 409


def test_generation_failure_is_a_clean_503(client, monkeypatch):
    from app.api import projects as mod
    from app.llm.client import ProviderUnavailable

    async def boom(*a, **k):
        raise ProviderUnavailable("groq 429")

    class FakeClient:
        def __init__(self, s):
            pass

        async def aclose(self):
            pass

    monkeypatch.setattr(mod, "generate_personas", boom)
    monkeypatch.setattr(mod, "LLMClient", FakeClient)
    pid = make_project(client)["id"]
    r = client.post(f"/projects/{pid}/personas/generate")
    assert r.status_code == 503 and "unavailable" in r.json()["detail"]


def test_creating_a_test_run_queues_a_job_with_validated_inputs(client, db):
    pid = make_project(client)["id"]
    preset = client.get("/personas/presets").json()[0]["id"]
    ok = client.post("/test-runs", json={"project_id": pid, "goal": "create an account",
                                         "persona_ids": [preset], "max_steps": 8})
    assert ok.status_code == 201 and ok.json()["status"] == "queued"
    job = db.query(Job).filter_by(test_run_id=ok.json()["id"]).one()
    assert job.status is RunStatus.queued
    assert job.payload == {"persona_ids": [preset], "max_steps": 8, "vision": False}

    def post(**kw):
        return client.post("/test-runs", json={"project_id": pid, "goal": "create an account",
                                               "persona_ids": [preset], **kw})

    assert post(strategy="nope").status_code == 422
    assert post(persona_ids=[999999]).status_code == 422
    assert post(persona_ids=[]).status_code == 422
    assert post(goal="x").status_code == 422
    assert client.post("/test-runs", json={"project_id": 9999, "goal": "abcd",
                                           "persona_ids": [preset]}).status_code == 404
    capped = post(max_steps=500).json()["id"]  # never above the server-side budget
    assert db.query(Job).filter_by(test_run_id=capped).one().payload["max_steps"] == 25


def test_persona_of_another_project_cannot_be_used(client):
    a, b = make_project(client)["id"], make_project(client)["id"]
    from app.api import projects as mod
    from app.models import Persona, PersonaSource

    db = client.app.dependency_overrides[mod.get_db]()
    p = Persona(project_id=a, name="Mine", source=PersonaSource.generated,
                traits=PRESETS["busy_power_user"].traits.model_dump())
    db.add(p)
    db.flush()
    r = client.post("/test-runs", json={"project_id": b, "goal": "buy a thing",
                                        "persona_ids": [p.id]})
    assert r.status_code == 422 and "different project" in r.json()["detail"]


def test_status_report_and_screenshot_serving(client, db, tmp_path, monkeypatch):
    from app.api import test_runs as mod

    pid = make_project(client)["id"]
    preset = client.get("/personas/presets").json()[0]["id"]
    run_id = client.post("/test-runs", json={"project_id": pid, "goal": "create an account",
                                             "persona_ids": [preset]}).json()["id"]
    pr = PersonaRun(test_run_id=run_id, persona_id=preset, steps_count=1)
    db.add(pr)
    db.flush()
    shots = tmp_path / "shots"
    shots.mkdir()
    (shots / "ok.png").write_bytes(b"\x89PNG fake")
    outside = tmp_path / "secret.txt"
    outside.write_text("secret")
    good = Step(persona_run_id=pr.id, idx=0, url="http://x/", observation_summary="o", action={},
                screenshot_path=str(shots / "ok.png"))
    evil = Step(persona_run_id=pr.id, idx=1, url="http://x/", observation_summary="o", action={},
                screenshot_path=str(outside))
    db.add_all([good, evil])
    db.flush()
    monkeypatch.setattr(mod, "get_settings", lambda: type("S", (), {
        "screenshot_dir": str(shots), "max_steps_per_persona": 25})())

    assert client.get(f"/test-runs/{run_id}").json()["personas"][0]["steps"] == 1
    assert client.get(f"/steps/{good.id}/screenshot").content == b"\x89PNG fake"
    assert client.get(f"/steps/{evil.id}/screenshot").status_code == 404  # outside the folder
    assert client.get("/steps/999999/screenshot").status_code == 404
    report = client.get(f"/test-runs/{run_id}/report").json()
    assert report["timeline"][next(iter(report["timeline"]))][0]["screenshot_url"] \
        == f"/steps/{good.id}/screenshot"
    assert client.get("/test-runs/99999").status_code == 404


def test_eval_results_endpoint_and_config(client, db):
    db.add(EvalResult(suite=EvalSuite.planted, model="m", prompt_strategy="s", recall=0.5,
                      precision=0.75, fp_rate=0.0, avg_cost=0.0, avg_steps=9.0))
    db.flush()
    rows = client.get("/eval/results").json()
    assert rows[0]["recall"] == 0.5 and rows[0]["suite"] == "planted"
    assert "benchmark_base_url" in client.get("/config").json()


def test_sse_event_generator_emits_steps_progress_and_end(db, monkeypatch):
    """The generator is driven directly with a fake poll: no clock, no second DB connection."""
    import asyncio

    from app.api import test_runs as mod

    polls = iter([
        ([{"id": 1, "step": 1}], "running", [{"name": "A", "steps": 1, "outcome": None}]),
        ([], "running", [{"name": "A", "steps": 1, "outcome": None}]),
        ([{"id": 2, "step": 2}], "done", [{"name": "A", "steps": 2, "outcome": "completed"}]),
        ([], "done", [{"name": "A", "steps": 2, "outcome": "completed"}]),
    ])
    monkeypatch.setattr(mod, "_poll", lambda run_id, after: next(polls))

    async def no_sleep(_):
        return None

    monkeypatch.setattr(mod.asyncio, "sleep", no_sleep)

    async def collect():
        return [chunk async for chunk in mod._events(1)]

    chunks = asyncio.run(collect())
    kinds = [c.split("\n")[0] for c in chunks if c.startswith("event:")]
    assert kinds == ["event: step", "event: progress", "event: step", "event: progress", "event: end"]
    assert json.loads(chunks[0].split("data: ")[1])["id"] == 1


def test_a_url_with_a_space_is_refused(client):
    r = client.post("/projects", json={"base_url": "https://exa mple.com", "audience_description": "testers"})
    assert r.status_code == 422 and "space" in r.json()["detail"]


def test_an_audience_of_only_spaces_is_refused(client):
    r = client.post("/projects", json={"base_url": "https://example.com", "audience_description": "   "})
    assert r.status_code == 422


def test_surrounding_spaces_are_trimmed(client):
    r = client.post("/projects", json={"base_url": " https://example.com ", "audience_description": " kids "})
    assert r.json()["base_url"] == "https://example.com" and r.json()["audience_description"] == "kids"
