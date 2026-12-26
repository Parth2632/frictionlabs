"""compare(): what the persona expected a click to do, against what the record says it did."""

from app.agent.devtools import ErrorLog
from app.analysis.compare import compare
from tests.test_compare_basics import record

SAVE = 'button "Save"'


def test_an_add_form_that_clears_and_lists_the_item_is_fine():
    added = record(emptied=["New task"], text_added=["Buy milk"])
    assert compare("submits", added, SAVE) is None


def test_clearing_the_form_next_to_an_error_is_data_loss():
    wiped = record(emptied=["Email"], text_added=["Something went wrong"])
    assert compare("submits", wiped, SAVE).category == "data_loss"


def test_a_visible_alert_means_the_page_did_answer():
    assert compare("saves", record(alerts=["Please enter a name"]), SAVE) is None


def test_a_failed_request_that_shows_nothing_is_a_silent_failure():
    failed = record(requests=[{"method": "POST", "path": "/save", "status": 500}])
    assert compare("saves", failed, SAVE).category == "vague_error"


def test_a_control_that_says_remove_may_remove():
    gone = record(text_removed=["USB hub"], text_added=["Your basket is empty"])
    assert compare("changes_setting", gone, 'button "Remove"') is None


def test_an_unchanged_record_is_not_reported_where_the_change_may_be_invisible():
    # A switch can change only its colour, and a link can open a new tab: the record sees neither.
    for expected in ("changes_setting", "shows_more", "opens_page"):
        assert compare(expected, record(), 'button "Dark mode"') is None


def test_an_unknown_expectation_or_empty_record_is_silent():
    assert compare("", record(), SAVE) is None
    assert compare("saves", {}, SAVE) is None


async def test_the_browsers_own_form_popup_counts_as_an_answer(page):
    """A required field left empty: the browser shows a popup that is not part of the page text."""
    await page.route("http://form.test/", lambda route: route.fulfill(
        content_type="text/html", body="<form><input required aria-label=Name><button>Save</button></form>"))
    await page.goto("http://form.test/")
    log = ErrorLog(page)
    await log.start_action()
    await page.click("button")
    done = await log.finish_action()
    assert done["blocked_fields"] == ["Name"]
    assert compare("saves", done, SAVE) is None


def test_a_request_with_no_response_counts_as_not_working():
    from app.analysis.compare import _nothing_happened

    assert _nothing_happened({"requests": [{"status": "failed"}, {"status": None}]})
    assert not _nothing_happened({"requests": [{"status": "failed"}, {"status": 201}]})
