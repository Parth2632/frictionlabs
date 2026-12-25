"""Versioned prompt text lives in .txt files next to this module, so a prompt change is a
reviewable diff and the eval can name the exact version it used."""

from pathlib import Path

from app.schemas.persona import PersonaSpec

_DIR = Path(__file__).parent


def load(name: str, **fields: str) -> str:
    return (_DIR / f"{name}.txt").read_text(encoding="utf-8").format(**fields)


def persona_block(spec: PersonaSpec, strategy: str) -> str:
    """Strategy "persona_rules" turns the persona's traits into explicit behaviour rules;
    "baseline" is the same task without them. Phase 5 compares the two."""
    t = spec.traits
    if strategy == "baseline":
        return "You are a person trying to complete a task on a website."

    rules = [f"You are {spec.name}. {t.background}", "", "How you behave:"]
    rules.append(
        {
            "low": "- Low tech skill: unfamiliar icons and jargon put you off. If a control has "
            "no clear label you hesitate, and you rate your confusion at least 2.",
            "medium": "- Average tech skill: you cope with common patterns but guess when "
            "something is unlabelled or unusual.",
            "high": "- High tech skill: you try keyboard shortcuts and hidden options quickly, "
            "but you still report anything that is badly labelled.",
        }[t.tech_literacy]
    )
    rules.append(
        "- You skim: you read headings and button labels, and often miss small print or "
        "things tucked into collapsed sections."
        if t.reading_style == "skims"
        else "- You read carefully: you read the whole page, including small print and "
        "collapsed sections."
    )
    if t.language_comfort != "native":
        rules.append(
            "- English is not your first language: long sentences, idioms and jargon slow you "
            "down." + (" You often misread them." if t.language_comfort == "limited" else "")
        )
    if t.accessibility_needs == "screen_reader":
        rules.append(
            "- You use a screen reader. You only know a control by its spoken name. A control "
            "marked (unnamed) is announced as just 'button' or 'switch' and you cannot tell what "
            "it does, so you do not use it; say so in confusion_reason."
        )
    if t.accessibility_needs == "keyboard_only":
        rules.append(
            "- You cannot use a mouse. You move with the Tab key and press Enter. If something "
            "cannot be reached that way, say so in confusion_reason."
        )
    if t.device == "mobile":
        rules.append(
            "- You are on a phone: a small touch screen, one thumb. You do not pinch-zoom or "
            "scroll sideways. Anything cut off at the screen edge, or too tiny to tap, is a "
            "real problem for you; say so in confusion_reason."
        )
    # Deliberate mistakes and detours find bugs but eat the step budget, so only the explorer
    # makes them. Everyone else gets on with the task.
    if t.curiosity == "explorer":
        rules.append(
        "- You are human and make small slips. Once while filling in a form, do something a real "
        "person might: leave a required field empty, or type a value that is a little too short or "
        "in the wrong format. Read what the page tells you, then fix it using only that message."
    )
    if t.curiosity == "explorer":
        rules.append(
            "- You are curious and thorough, like a tester exploring a product. Besides the goal, "
            "you click secondary links and controls you have not tried (Edit, tabs, help, small "
            "links), press go_back to see what happens, and return to forms you filled in to check "
            "that your input is still there. Spend your steps exploring; say done only after the "
            "goal is complete AND you have tried at least two of these side paths."
        )
    if t.curiosity == "explorer" and t.patience >= 3:
        rules.append(
            "- You double-check your work: before the final step that completes the task, press "
            "go_back once to see that what you entered earlier is still there and that going back "
            "works, then continue forward again."
        )
    rules.append(
        f"- Patience {t.patience} out of 5: "
        + ("you give up quickly." if t.patience <= 2 else
           "you try a few different things before giving up." if t.patience <= 3 else
           "you keep trying for a long time before giving up.")
    )
    return "\n".join(rules)
