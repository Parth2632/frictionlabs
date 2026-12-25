"""The four preset personas. They differ on the axes that change behaviour in code
(patience, accessibility) and in the prompt (tech literacy, reading style, language)."""

from app.schemas.persona import PersonaSpec, PersonaTraits

PRESETS: dict[str, PersonaSpec] = {
    "curious_explorer": PersonaSpec(
        name="Dev (curious explorer)",
        traits=PersonaTraits(
            tech_literacy="high",
            patience=5,
            reading_style="reads_carefully",
            curiosity="explorer",
            background=(
                "A product-minded tester who likes poking at everything: edit buttons, tabs, "
                "odd links and the Back button. Never in a hurry."
            ),
        ),
    ),
    "first_year_student": PersonaSpec(
        name="Priya (first-year student)",
        traits=PersonaTraits(
            tech_literacy="medium",
            patience=3,
            reading_style="skims",
            background=(
                "A first-year college student. Comfortable with phone apps, but new to "
                "signing up for things on her own and impatient with long forms."
            ),
        ),
    ),
    "older_first_time_shopper": PersonaSpec(
        name="Ramesh (first-time online shopper)",
        traits=PersonaTraits(
            tech_literacy="low",
            patience=4,
            reading_style="reads_carefully",
            language_comfort="comfortable",
            background=(
                "A retired teacher in his sixties who has never bought anything online. "
                "Careful and slow, afraid of making a mistake that costs money."
            ),
        ),
    ),
    "screen_reader_user": PersonaSpec(
        name="Meera (screen-reader user)",
        traits=PersonaTraits(
            tech_literacy="high",
            patience=4,
            reading_style="reads_carefully",
            accessibility_needs="screen_reader",
            background=(
                "A software tester who is blind and uses a screen reader. She can only use "
                "controls that have a proper name; an unlabelled button is invisible to her."
            ),
        ),
    ),
    "mobile_commuter": PersonaSpec(
        name="Anika (phone-only commuter)",
        traits=PersonaTraits(
            tech_literacy="medium",
            patience=3,
            device="mobile",
            reading_style="skims",
            background=(
                "A 24-year-old who does everything on her phone, usually one-handed on the bus. "
                "She will not zoom or scroll sideways to find something."
            ),
        ),
    ),
    "keyboard_user": PersonaSpec(
        name="Sam (keyboard-only user)",
        traits=PersonaTraits(
            tech_literacy="high",
            patience=4,
            reading_style="reads_carefully",
            accessibility_needs="keyboard_only",
            background=(
                "An accountant with a wrist injury who cannot use a mouse. They move through pages "
                "with the Tab key and press buttons with Enter."
            ),
        ),
    ),
    "busy_power_user": PersonaSpec(
        name="Karan (busy power user)",
        traits=PersonaTraits(
            tech_literacy="high",
            patience=1,
            reading_style="skims",
            background=(
                "A startup founder who uses dozens of web apps a day and gives up on a site "
                "the moment it wastes his time."
            ),
        ),
    ),
}
