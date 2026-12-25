"""compare(): what the persona expected a click to do, against what the record says it did."""

from app.analysis.compare import compare
from exercises.test_compare import record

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
