"""On a site not marked safe, a persona must not be able to send anything."""

from app.agent import netguard
from app.agent.browser import BrowserSession
from app.agent.runner import get_or_create_preset, get_or_create_project, run_test
from app.models import PersonaRun, Step
from app.personas.presets import PRESETS
from tests.fakes import FakeLLM, click, give_up

FORM = """<!doctype html><title>Join</title><h1>Join</h1>
<form method="post" action="/send"><input type="hidden" name="a" value="1">
<button>Send it</button></form>"""


async def _visit(db, agent_settings, url):
    llm = FakeLLM([click("Send it"), click("Send it")])
    project = get_or_create_project(db, url, "join")
    persona = get_or_create_preset(db, next(iter(PRESETS.values())))
    result, _ = await run_test(db, llm, agent_settings, project, [persona], url=url, goal="join", max_steps=2)
    run = db.query(PersonaRun).filter(PersonaRun.test_run_id == result.id).one()
    return run, db.query(Step).filter(Step.persona_run_id == run.id).order_by(Step.idx).all()


async def test_a_form_is_not_sent_to_a_site_that_is_not_safe(db, agent_settings, serve_dir, monkeypatch):
    monkeypatch.setattr(netguard, "LOCAL_HOSTS", ())  # make the local test server count as public
    url = serve_dir({"index.html": FORM})
    run, steps = await _visit(db, agent_settings, url + "/")
    assert run.outcome.value == "blocked"
    assert len(steps) == 1 and steps[0].outcome.startswith("blocked: nothing was sent")
    assert steps[0].signals["errors"] == [] and steps[0].signals["devtools"] == {}


# What an analytics script does: posts as soon as the page is open, and trips over an empty answer.
BEACON = "<script>fetch('/collect', {method: 'POST'}).then(r => r.json())</script>"


async def test_a_pages_own_background_request_does_not_end_the_visit(db, agent_settings, serve_dir,
                                                                     monkeypatch):
    monkeypatch.setattr(netguard, "LOCAL_HOSTS", ())
    url = serve_dir({"index.html": f'<title>A</title><a href="/b.html">Next page</a>{BEACON}',
                     "b.html": f'<title>B</title><h1>B</h1><a href="/">Back home</a>{BEACON}'})
    llm = FakeLLM([click("Next page"), click("Back home"), give_up("seen enough")])
    project = get_or_create_project(db, url + "/", "look")
    persona = get_or_create_preset(db, next(iter(PRESETS.values())))
    run, _ = await run_test(db, llm, agent_settings, project, [persona], url=url + "/", goal="look",
                            max_steps=2)
    visit = db.query(PersonaRun).filter(PersonaRun.test_run_id == run.id).one()
    steps = db.query(Step).filter(Step.persona_run_id == visit.id).order_by(Step.idx).all()
    assert visit.outcome.value != "blocked" and len(steps) >= 2
    assert [e for s in steps for e in (s.signals or {}).get("errors", [])] == []


async def test_a_button_that_sends_by_script_still_ends_the_visit(db, agent_settings, serve_dir,
                                                                  monkeypatch):
    monkeypatch.setattr(netguard, "LOCAL_HOSTS", ())
    url = serve_dir({"index.html": "<title>A</title><button "
                     "onclick=\"fetch('/send', {method: 'POST'})\">Send it</button>"})
    run, steps = await _visit(db, agent_settings, url + "/")
    assert run.outcome.value == "blocked" and steps[0].outcome.startswith("blocked: nothing was sent")


async def test_an_error_caused_by_holding_a_request_stays_muted_after_leaving_the_page(
        serve_dir, monkeypatch):
    monkeypatch.setattr(netguard, "LOCAL_HOSTS", ())
    url = serve_dir({"index.html": f"<title>A</title>{BEACON}", "b.html": "<title>B</title>"})
    async with BrowserSession(safe_hosts=[]) as browser:
        await browser.page.goto(url + "/")
        await browser.page.wait_for_timeout(500)
        await browser.page.goto(url + "/b.html")
        assert browser.errors.drain() == []
