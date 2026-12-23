from sqlalchemy import select

from app.agent.blockers import detect_blocker, dismiss_overlay
from app.agent.perception import perceive
from app.agent.runner import (
    create_test_run,
    finish_test_run,
    get_or_create_preset,
    get_or_create_project,
    run_persona,
)
from app.analysis.aggregator import aggregate
from app.models import FrictionPoint, PersonaOutcome
from app.personas.presets import PRESETS
from tests.fakes import FakeLLM, done

BANNER = """
<main><h1>Shop</h1><button id="buy">Buy now</button></main>
<div id="cookie-banner" style="position:fixed;bottom:0;left:0;right:0;background:#eee;padding:12px">
  We use cookies. <button id="acc">Accept all</button> <button id="rej">Reject all</button>
</div>
"""


async def test_cookie_banner_is_dismissed_preferring_reject(page):
    await page.set_content(BANNER)
    assert await dismiss_overlay(page) == "Reject all"  # privacy-first choice


async def test_page_without_a_banner_is_left_alone(page):
    await page.set_content("<main><button>Buy</button></main>")
    assert await dismiss_overlay(page) is None


async def test_a_dialog_with_only_accept_is_accepted(page):
    await page.set_content('<div role="dialog"><p>Cookies</p><button>I agree</button></div>')
    assert await dismiss_overlay(page) == "I agree"


async def test_captcha_is_detected(page):
    await page.set_content("<main><h1>Security check</h1><p>Please verify you are human.</p>"
                           "<button>Continue</button></main>")
    b = detect_blocker(await perceive(page), "buy a laptop")
    assert b and b.kind == "captcha"


LOGIN = ('<main><h1>Welcome back</h1><label for="u">Email</label><input id="u">'
         '<label for="p">Password</label><input id="p" type="password">'
         "<button>Log in</button></main>")


async def test_login_wall_detected_unless_the_goal_is_to_log_in(page):
    await page.set_content(LOGIN)
    obs = await perceive(page)
    assert detect_blocker(obs, "find a laptop under 60k").kind == "login_wall"
    assert detect_blocker(obs, "log in to my account") is None


async def test_signup_form_is_not_a_login_wall(page, site_url):
    await page.goto(site_url + "/signup/")
    assert detect_blocker(await perceive(page), "create an account") is None


async def test_login_wall_ends_the_run_as_blocked_and_is_reported(db, serve_dir, agent_settings):
    base = serve_dir({"index.html": LOGIN})
    llm = FakeLLM([done()])  # never consulted: the run ends before the first decision
    project = get_or_create_project(db, base, "see my orders")
    test_run = create_test_run(db, project, "see my orders", llm)
    persona = get_or_create_preset(db, PRESETS["first_year_student"])
    result = await run_persona(db, llm, agent_settings, test_run, persona, url=base + "/")
    finish_test_run(db, test_run)
    assert result.outcome is PersonaOutcome.blocked and result.steps == 1

    aggregate(db, test_run.id)
    points = list(db.scalars(select(FrictionPoint).where(FrictionPoint.test_run_id == test_run.id)))
    barrier = [p for p in points if p.category == "access_barrier"]
    assert len(barrier) == 1 and barrier[0].severity == 4
