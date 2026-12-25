from types import SimpleNamespace

from sqlalchemy import select

from app.agent.runner import get_or_create_preset, get_or_create_project, run_test
from app.analysis import aggregator as agg
from app.analysis.report import build_report, render_markdown
from app.models import FrictionPoint
from app.personas.presets import PRESETS
from tests.fakes import FakeLLM, click, give_up, type_into

_ids = iter(range(1, 10_000))


def step(idx, url="http://x/p", action=None, outcome="ok: x", **signals):
    sig = {"fp": f"f{idx}", "content_fp": f"c{idx}", "alerts": [], "words": [], "unnamed": [],
           "n_controls": 3, "collapsed": False, "target": None}
    sig.update(signals)
    return SimpleNamespace(id=next(_ids), idx=idx, url=url, action=action or {"type": "click"},
                           outcome=outcome, signals=sig)


def cats(findings):
    return sorted((f.category, f.key) for f in findings)


def test_unnamed_control_is_found():
    f = agg.detect(1, [step(0, unnamed=[{"role": "button", "context": "Password"}])])
    assert [(x.category, x.key) for x in f] == [("unlabelled_control", "button")]


def test_vague_error_vs_specific_error_vs_error_naming_something_unseen():
    words = ["email", "address", "name", "continue"]
    vague = agg.detect(1, [step(0, alerts=["Something went wrong. Please try again."], words=words)])
    code = agg.detect(1, [step(0, alerts=["Error 422"], words=words)])
    specific = agg.detect(1, [step(0, alerts=["Enter a valid email address, e.g. name@example.com."],
                                   words=words)])
    unseen = agg.detect(1, [step(0, alerts=["Please choose a delivery slot."], words=words)])
    assert [f.category for f in vague] == ["vague_error"]
    assert [f.category for f in code] == ["vague_error"]
    assert specific == []  # names a field that is on the page: a good error
    assert [f.category for f in unseen] == ["hidden_required_field"]
    assert "slot" in unseen[0].description


def test_silent_submit_is_hidden_required_only_when_a_section_is_collapsed():
    target = {"role": "button", "name": "Finish", "context": ""}
    click_finish = {"type": "click", "id": 5}
    same = {"content_fp": "same"}
    with_details = [step(0, action=click_finish, target=target, collapsed=True, **same),
                    step(1, **same)]
    without = [step(0, action=click_finish, target=target, **same), step(1, **same)]
    assert agg.detect(1, with_details)[0].category == "hidden_required_field"
    assert agg.detect(1, without)[0].category == "vague_error"
    # A button that is not submit-like (e.g. a toggle) doing nothing visible is not a finding.
    toggle = {"role": "button", "name": "Show password", "context": ""}
    assert agg.detect(1, [step(0, action=click_finish, target=toggle, **same), step(1, **same)]) == []


def test_dead_end_and_back_navigation():
    assert agg.detect(1, [step(0, n_controls=0)])[0].category == "dead_end"
    nowhere = "failed: There is no previous page to go back to."
    stuck = step(1, url="http://x/two", action={"type": "go_back"}, outcome=nowhere)
    assert agg.detect(1, [step(0, url="http://x/one"), stuck])[0].category == "broken_navigation"
    # Back on the very first page has nothing to go back to: that is not the site's fault.
    first_page = step(0, url="http://x/one", action={"type": "go_back"}, outcome=nowhere)
    assert agg.detect(1, [first_page]) == []
    # Walking Back through history until it runs out is not a broken Back button either.
    walked = [step(0, url="http://x/one"), step(1, url="http://x/two", action={"type": "go_back"}),
              step(2, url="http://x/one", action={"type": "go_back"}, outcome=nowhere)]
    assert agg.detect(1, walked) == []
    same_content = [step(0, url="http://x/s#a", action={"type": "go_back"}, content_fp="same"),
                    step(1, url="http://x/s#b", content_fp="same")]
    assert agg.detect(1, same_content)[0].category == "broken_navigation"


def test_retyping_after_leaving_and_returning_is_data_loss_caused_by_the_navigation_step():
    name = {"role": "textbox", "name": "Full name", "context": "", "state": "empty"}
    back = {"role": "link", "name": "Edit shipping", "context": ""}
    typed = {"type": "type", "id": 2, "text": "Asha"}
    steps = [step(0, url="http://x/ship", action=typed, target=name),
             step(1, url="http://x/ship", action={"type": "click"}),           # continue
             step(2, url="http://x/review", action={"type": "click"}, target=back),
             step(3, url="http://x/ship", action=typed, target=name)]          # empty again
    loss = [f for f in agg.detect(1, steps) if f.category == "data_loss"]
    assert len(loss) == 1
    assert loss[0].page == "/review" and "Edit shipping" in loss[0].element


def test_page_identity_ignores_host_index_and_fragment():
    assert agg.norm_page("http://a:1/signup/index.html#x") == "/signup/"
    assert agg.norm_page("http://b/signup/") == "/signup/"


def test_severity_rises_with_struggle_and_prevalence():
    assert agg._severity("unlabelled_control", 1, 4, False) == 2
    assert agg._severity("unlabelled_control", 1, 4, True) == 3
    assert agg._severity("unlabelled_control", 4, 4, True) == 4
    assert agg._severity("access_barrier", 4, 4, True) == 4  # capped


async def test_two_personas_on_signup_cluster_into_ranked_friction_points(db, site_url, agent_settings):
    def script():
        return FakeLLM([
            type_into("Email address", "a@example.com"), type_into("Password", "weakpass1"),
            click("Create account"), type_into("Full name", "Test"),
            click("Finish"),                       # silent: the required box is collapsed
            click("Additional options"), click("I agree to the data processing terms (required)"),
            click("Finish"),                       # vague error: weak password
            give_up("the form keeps rejecting me"),
        ])

    url = site_url + "/signup/"
    project = get_or_create_project(db, url, "create an account")
    personas = [get_or_create_preset(db, PRESETS[k])
                for k in ("first_year_student", "older_first_time_shopper")]

    class Rotating(FakeLLM):  # a fresh script for each persona
        def __init__(self):
            super().__init__([])
            self.scripts = [script(), script()]
            self.current = -1

        async def complete_structured(self, messages, schema, **kw):
            if schema.__name__ == "Plan":
                self.current += 1  # each persona starts with a plan call
            return await self.scripts[self.current].complete_structured(messages, schema, **kw)

    test_run, results = await run_test(db, Rotating(), agent_settings, project, personas,
                                       url=url, goal="create an account")
    assert [r.outcome.value for r in results] == ["gave_up", "gave_up"]

    points = list(db.scalars(select(FrictionPoint).where(FrictionPoint.test_run_id == test_run.id)))
    by_cat = {p.category: p for p in points}
    assert {"unlabelled_control", "hidden_required_field", "vague_error"} <= set(by_cat)
    assert all(p.persona_hits == 2 for p in by_cat.values())  # both personas hit each of them
    assert by_cat["hidden_required_field"].page_url == "/signup/profile.html"
    assert by_cat["vague_error"].severity == 4  # base 3, +1: they gave up after hitting it
    assert len(by_cat["vague_error"].evidence_step_ids) == 2  # one piece of evidence per persona

    # Re-aggregating is idempotent (no duplicate rows).
    again = agg.aggregate(db, test_run.id)
    assert len(again) == len(points)

    report = build_report(db, test_run.id)
    assert report["summary"]["personas"] == 2 and report["summary"]["completion_rate"] == 0.0
    top = report["friction"][0]
    assert top["severity"] == 4 and len(top["evidence"]) == 2
    assert top["evidence"][0]["screenshot_path"]
    md = render_markdown(report)
    assert "Friction points (worst first)" in md and "hidden required field" in md


def test_click_blocked_by_an_overlay_is_an_obscured_element_finding():
    msg = ('failed: The browser could not do that: Locator.click: Timeout 3000ms exceeded. '
           'It is covered by another element: <div class="promo" role="complementary">Summer sale')
    target = {"role": "button", "name": "Next", "context": ""}
    found = agg.detect(1, [step(0, action={"type": "click"}, outcome=msg, target=target)])
    assert [f.category for f in found] == ["obscured_element"]
    assert 'button "Next"' in found[0].element and "promo" in found[0].description


def test_retyping_into_a_field_that_still_holds_the_text_is_not_data_loss():
    still_full = {"role": "textbox", "name": "Full name", "context": "", "state": 'value: "Asha"'}
    typed = {"type": "type", "id": 2, "text": "Asha"}
    steps = [step(0, url="http://x/ship", action=typed, target=still_full),
             step(1, url="http://x/ship", action={"type": "click"}),
             step(2, url="http://x/ship", action=typed, target=still_full)]
    assert [f for f in agg.detect(1, steps) if f.category == "data_loss"] == []


def test_coming_back_to_a_fresh_form_after_a_success_page_is_not_data_loss():
    email = {"role": "textbox", "name": "Email address", "context": "", "state": "empty"}
    typed = {"type": "type", "id": 2, "text": "a@example.com"}
    steps = [step(0, url="http://x/form", action=typed, target=email),
             step(1, url="http://x/thanks", title="Thanks for subscribing",
                  text_excerpt="You are subscribed."),
             step(2, url="http://x/form", action=typed, target=email)]
    assert [f for f in agg.detect(1, steps) if f.category == "data_loss"] == []


def test_plain_status_text_is_not_reported_as_an_error():
    found = agg.detect(1, [step(0, url="http://x/s", alerts=["Marketing emails: enabled"],
                                words=["settings"]),
                           step(1, url="http://x/s", alerts=["Your changes have been saved."],
                                words=["settings"])])
    assert [f for f in found if f.category in ("hidden_required_field", "vague_error")] == []


def test_an_error_that_shows_an_example_does_not_name_a_missing_item():
    alert = "Enter an email address like name@example.com."
    assert agg.detect(1, [step(0, alerts=[alert], words=["email", "address"])]) == []


def test_reloading_the_page_from_its_own_link_is_not_data_loss():
    name = {"role": "textbox", "name": "Email address", "context": "", "state": "empty"}
    typed = {"type": "type", "id": 3, "text": "a@example.com"}
    steps = [step(0, url="http://x/control/", action=typed, target=name),
             step(1, url="http://x/control/", target={"role": "disclosure", "name": "Why?"}),
             step(2, url="http://x/control/", target={"role": "link", "name": "Maple Weekly"}),
             step(3, url="http://x/control/", action=typed, target=name)]
    assert [f for f in agg.detect(1, steps) if f.category == "data_loss"] == []


def test_loss_after_leaving_the_page_is_still_reported_if_the_header_link_was_used_later():
    name = {"role": "textbox", "name": "Email address", "context": "", "state": "empty"}
    typed = {"type": "type", "id": 3, "text": "a@example.com"}
    steps = [step(0, url="http://x/form", action=typed, target=name),
             step(1, url="http://x/form"),
             step(2, url="http://x/next", target={"role": "link", "name": "Back"}),
             step(3, url="http://x/form", target={"role": "link", "name": "Home"}),
             step(4, url="http://x/form", action=typed, target=name)]
    assert [f.category for f in agg.detect(1, steps) if f.category == "data_loss"] == ["data_loss"]


def test_a_field_the_persona_emptied_themselves_is_not_data_loss():
    name = {"role": "textbox", "name": "First name", "context": "", "state": "empty"}
    typed = {"type": "type", "id": 4, "text": "John"}
    steps = [step(0, url="http://x/form", action=typed, target=name),
             step(1, url="http://x/form", action={"type": "type", "id": 4, "text": ""}, target=name),
             step(2, url="http://x/form", action=typed, target=name)]
    assert [f for f in agg.detect(1, steps) if f.category == "data_loss"] == []
