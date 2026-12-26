"""One fixed piece of advice per friction category. Written by hand, not by a model, so it
can't invent a cause the evidence doesn't show."""

_FIXES = {
    "unlabelled_control": "Give the control visible text or an aria-label that says what it does.",
    "mouse_only_control": "Use a real <button> or link, or add tabindex=\"0\" and "
                          "handle the Enter and Space keys.",
    "missing_alt_text": "Give each image an alt text that says what it shows, "
                        "or alt=\"\" if it is decoration.",
    "accessibility_rule": "Fix the rule named above; axe-core's documentation shows how for each one.",
    "misleading_label": "Rename the control so it says what actually happens when it is used.",
    "hidden_required_field": "Show every required field and mark it before the form is submitted.",
    "vague_error": "Say which field is wrong and how to fix it, next to that field.",
    "data_loss": "Keep what the user typed when showing an error or going back.",
    "broken_navigation": "Point the link or button at a working page and check it in a test.",
    "dead_end": "Make the action respond, or say why it can't yet and what to do next.",
    "access_barrier": "Offer a way past the login or check for people who can't get through it.",
    "low_contrast": "Darken the text or lighten its background to at least 4.5:1 contrast.",
    "obscured_element": "Move or close whatever covers the control, including on small screens.",
    "fake_affordance": "Make it do what it looks like it does, or stop styling it as clickable.",
    "layout_overflow": "Let the content wrap or shrink so it fits the width of the screen.",
    "small_target": "Make the tap area at least 24 by 24 pixels, ideally 44 by 44.",
    "late_charge": "Show every charge and the full total as early as the first price.",
    "code_error": "Open the browser console on this page, reproduce the step and fix the error.",
    "failed_request": "Check why the server rejected this request and show the user a clear message.",
}


_NO_WAY_ON = ("nothing to click", "no links, buttons or fields")


def suggested_fix(category: str, description: str = "") -> str | None:
    if category == "dead_end" and any(said in description for said in _NO_WAY_ON):
        return "Add a link back or a next step, so visitors are not left with only the Back button."
    return _FIXES.get(category)
