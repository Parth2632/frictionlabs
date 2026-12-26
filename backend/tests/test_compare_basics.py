"""compare() on the plain cases, and the record the other compare tests are built from."""

from app.analysis.compare import compare


def record(**facts):
    empty = {"url": None, "history": 0, "storage": [], "requests": [], "text_added": [],
             "text_removed": [], "alerts": [], "filled": [], "emptied": []}
    return empty | facts


def test_a_save_that_saved_is_fine():
    done = record(requests=[{"method": "POST", "path": "/profile", "status": 200}],
                  text_added=["Changes saved"])
    assert compare("saves", done, 'button "Save"') is None


def test_a_save_that_did_nothing_is_a_silent_failure():
    assert compare("saves", record(), 'button "Save"').category == "vague_error"


def test_a_save_that_emptied_the_form_lost_data():
    wiped = record(emptied=["Display name"])
    assert compare("saves", wiped, 'button "Save"').category == "data_loss"


def test_keeping_that_deletes_is_misleading():
    gone = record(text_removed=["USB hub 1,299"], text_added=["Your basket is empty"],
                  storage=["local:cart"])
    assert compare("saves", gone, 'button "Keep for later"').category == "misleading_label"


def test_back_that_keeps_the_same_address_and_screen_is_broken():
    assert compare("goes_back", record(), 'link "Back"').category == "broken_navigation"


def test_opening_a_page_is_fine():
    moved = record(url=["/a", "/b"], history=1, text_added=["Prices"])
    assert compare("opens_page", moved, 'link "Prices"') is None


def test_showing_more_is_fine_without_a_new_address():
    assert compare("shows_more", record(text_added=["Delivery options"]), 'button "More"') is None


def test_expecting_nothing_never_reports():
    assert compare("nothing", record(), 'button "?"') is None
