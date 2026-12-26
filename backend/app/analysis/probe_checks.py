"""What the prober's records show. Pure functions: no browser, no model."""

import re

from app.agent.devtools import SCRIPT_ERROR
from app.agent.prober import PROBE_VALUES
from app.analysis.aggregator import (
    _ERRORISH,
    BROKEN_NAV,
    CODE_ERROR,
    DATA_LOSS,
    DEAD_END,
    FAILED_REQ,
    HIDDEN_REQUIRED,
    VAGUE_ERROR,
    _silent_rejection,
)
from app.analysis.textutil import key_words, words

PREFIX = "Found by probe: "


def _lost(typed: dict, now: dict) -> list[str]:
    """Fields still on screen that no longer hold what the probe typed."""
    return [n for n, v in typed.items() if v in PROBE_VALUES and n in now and now[n] != v]


def _check(record: dict) -> list[tuple[str, str]]:
    """(category, what happened) pairs for one record."""
    out = [(CODE_ERROR, f"using {record['control']} raised a script error: {e['text']}")
           for e in record["errors"] if e["kind"] == SCRIPT_ERROR]
    kind, control = record["probe"], record["control"]
    before, after = record.get("before") or {}, record.get("after") or {}
    if not after:
        return out
    change = record.get("change") or {}
    new_lines = [line for line in after.get("lines", []) if line not in before.get("lines", [])]

    if kind == "submit_empty":
        if refused := _silent_rejection({"devtools": change}):
            out.append((FAILED_REQ, f"submitting the empty form, the server refused ({refused}) "
                        "and the page did not say why"))
        elif (after["url"] == before["url"] and not new_lines and not change.get("requests")
              and not after.get("invalid")):
            out.append((VAGUE_ERROR, f"pressing {control} with the form empty did nothing and "
                        "showed no message"))
        for line in new_lines + change.get("alerts", []):
            if not _ERRORISH.search(line):
                continue
            named = key_words(line)
            unseen = named - words(" ".join(before.get("lines", []) + before.get("names", [])))
            if not named:
                out.append((VAGUE_ERROR, f'the only message is "{line}", which does not say what '
                            "is wrong"))
            elif unseen:
                out.append((HIDDEN_REQUIRED, f'the error "{line}" mentions '
                            f'{", ".join(sorted(unseen))}, which was not visible on the page'))

    if kind == "submit_long":
        # Only a message that says nothing: one that names anything has explained itself.
        for line in new_lines + change.get("alerts", []):
            if len(line) < 120 and _ERRORISH.search(line) and not key_words(line):
                out.append((VAGUE_ERROR, f'after a very long entry, the only message is "{line}", '
                            "which does not say what is wrong"))

    if kind == "dropdown" and (lost := _lost(before.get("values", {}), after.get("values", {}))):
        out.append((DATA_LOSS, f"choosing from {control} emptied what was typed into "
                    f"{', '.join(lost)}"))

    if kind == "navigate":
        # A feed or a plain file has nothing to click by nature.
        if after.get("controls") == 0 and after.get("kind", "text/html") == "text/html":
            out.append((DEAD_END, f"{control} leads to a page with nothing to click"))
        back = record.get("back")
        if back:
            # Another "#..." on the same screen is a map position or an anchor, not another page.
            moved = (back["url"].split("#")[0] != before["url"].split("#")[0]
                     or (back["url"] != before["url"] and back["lines"] != before["lines"]))
            if moved:
                out.append((BROKEN_NAV, f"after {control}, the browser's Back button did not "
                            "return to the page it came from"))
            elif back["lines"] == after["lines"] and back["lines"] != before["lines"]:
                out.append((BROKEN_NAV, f"after {control}, Back changed the address but not what "
                            "is on screen"))
        returned = record.get("returned") or back
        if record.get("typed") and returned and returned["url"] == before["url"]:
            if lost := _lost(before.get("values", {}), returned.get("values", {})):
                out.append((DATA_LOSS, f"leaving by {control} and coming back lost what was typed "
                            f"into {', '.join(lost)}"))
    return out


def _fault(error: str) -> str:
    """The error without the address of the page that happened to load it, so that one broken
    script counts once. Stored text is cut at a fixed length, so only its start is compared."""
    return re.sub(r"The page at '[^']*' ", "", error)[:90]


def probe_findings(records: list[dict], already: list[str] | None = None,
                   reported: list[tuple[str, str, str]] | None = None) -> list[dict]:
    """One finding per (page, category, control), labelled as coming from the prober. A script
    error is one fault however many controls and pages show it, and one that is already in the
    report (``already``: its descriptions; ``reported``: page, category, control) is not repeated."""
    found = {}
    for record in records:
        for category, text in _check(record):
            page = record["page"]  # where the control is, which is where it gets fixed
            if (page, category, record["control"]) in (reported or []):
                continue
            key = (page, category, record["control"])
            if category == CODE_ERROR:
                error = text.split(" raised a script error: ", 1)[-1]
                if any(_fault(error) in _fault(said.split(" raised a script error: ", 1)[-1])
                       for said in already or []):
                    continue
                key = ("", category, _fault(error))
            found.setdefault(key, {"page": page, "category": category,
                                   "element": record["control"],
                                   "description": PREFIX + text + "."})
    return list(found.values())
