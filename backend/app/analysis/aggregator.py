"""Turn raw persona traces into a ranked list of friction points.

Two stages:
1. DETECT (per persona run): rule-based detectors read the machine-readable `signals` stored with
   each step. They are deterministic and cite the exact steps as evidence.
2. CLUSTER (per test run): the same issue found by several personas becomes one friction point
   with persona_hits = number of distinct personas that ran into it.

Why rules first: in Phase 3 the model rated its own confusion 0 on every step, even next to an
error message. Behaviour (an error appeared, a click did nothing, the user had to retype
everything, the page had no way out) is a much more reliable signal than self-report.
An optional LLM pass (llm_findings) adds issues rules cannot see, such as a label that
contradicts what the control did.
"""

import re
from collections import defaultdict
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.agent.devtools import REJECTED, SCRIPT_ERROR
from app.analysis.charges import late_charges
from app.analysis.textutil import key_words
from app.models import FrictionPoint, PersonaOutcome, PersonaRun, Step

UNLABELLED = "unlabelled_control"
MOUSE_ONLY = "mouse_only_control"
MISLEADING = "misleading_label"
HIDDEN_REQUIRED = "hidden_required_field"
VAGUE_ERROR = "vague_error"
DATA_LOSS = "data_loss"
BROKEN_NAV = "broken_navigation"
DEAD_END = "dead_end"
# v2: reported by the vision model (screenshots) or by DOM metrics on mobile viewports
LOW_CONTRAST, OBSCURED = "low_contrast", "obscured_element"
FAKE_AFFORDANCE, OVERFLOW, SMALL_TARGET = "fake_affordance", "layout_overflow", "small_target"
ACCESS_BARRIER = "access_barrier"  # login wall / CAPTCHA: not a planted bug, but always reported
CODE_ERROR, FAILED_REQ = "code_error", "failed_request"  # seen by the browser, not the persona
LATE_CHARGE = "late_charge"
MISSING_ALT, A11Y_RULE = "missing_alt_text", "accessibility_rule"  # from axe-core

BASE_SEVERITY = {
    MOUSE_ONLY: 3, UNLABELLED: 2, MISLEADING: 3, HIDDEN_REQUIRED: 3, VAGUE_ERROR: 3,
    DATA_LOSS: 3, BROKEN_NAV: 2, DEAD_END: 3, ACCESS_BARRIER: 4,
    LOW_CONTRAST: 3, OBSCURED: 3, FAKE_AFFORDANCE: 2, OVERFLOW: 3, SMALL_TARGET: 2,
    LATE_CHARGE: 4, CODE_ERROR: 2, FAILED_REQ: 2, MISSING_ALT: 2, A11Y_RULE: 1,
}

# A button whose name looks like "submit the form". Clicking one and seeing nothing happen is
# a silent failure; clicking a toggle or tab and seeing nothing is not (they may change no text).
_SUBMIT_LIKE = re.compile(
    r"^(finish|submit|continue|next|save|create|register|place|pay|confirm|send|done|update|"
    r"apply|subscribe|sign)",
    re.IGNORECASE,
)


def unnamed_finding(item: dict) -> tuple[str, str]:
    """(element, description) for a control that has no accessible name."""
    ctx = item.get("context") or ""
    near = f' near "{ctx}"' if ctx else ""
    sits = f' (it sits near: "{ctx}")' if ctx else ""
    return (f'{item["role"]} with no accessible name{near}',
            f"A {item['role']} has no name, so a screen reader or a text-only reader cannot tell "
            f"what it does{sits}.")


def norm_page(url: str) -> str:
    """Host-independent page identity: path only, with /index.html and fragments dropped."""
    path = urlsplit(url).path or "/"
    return path[: -len("index.html")] if path.endswith("/index.html") else path


@dataclass
class Finding:
    persona_run_id: int
    step_id: int
    page: str
    category: str
    element: str  # human description of the thing at fault
    description: str
    key: str  # what makes two findings "the same issue" when clustering
    extra: dict = field(default_factory=dict)


def _sig(step: Step) -> dict:
    return step.signals or {}


def detect(persona_run_id: int, steps: list[Step]) -> list[Finding]:
    """Run every detector over one persona's steps (ordered by idx)."""
    found: list[Finding] = []
    seen_alerts: set[tuple[str, str]] = set()

    for at, label, amount in late_charges(steps, norm_page):
        found.append(Finding(
            persona_run_id, steps[at].id, norm_page(steps[at].url), LATE_CHARGE, label,
            f'Possible issue: "{label}" ({amount}) first appears here; no earlier page that '
            "showed a price mentioned it.", label.lower(), {}))

    for i, step in enumerate(steps):
        sig, page = _sig(step), norm_page(step.url)
        nxt = steps[i + 1] if i + 1 < len(steps) else None

        def add(category, element, description, key, at=step, **extra):
            found.append(Finding(persona_run_id, at.id, norm_page(at.url), category, element,
                                 description, key, extra))

        # --- blocked by a login wall / CAPTCHA ---
        if sig.get("blocker"):
            add(ACCESS_BARRIER, f"{sig['blocker'].replace('_', ' ')} on {page}",
                step.outcome.removeprefix("blocked: "), sig["blocker"])
            continue

        # --- what DevTools would show: the errors behind a "nothing happened" ---
        for err in sig.get("errors", []):
            tgt = sig.get("target") or {}
            after = f' (seen around using {tgt["role"]} "{tgt["name"]}")' if tgt.get("name") else ""
            script = err["kind"] == SCRIPT_ERROR
            add(CODE_ERROR if script else FAILED_REQ,
                "the page's script" if script else "a request the page made",
                f"{'The page raised an error' if script else 'A request failed'}: "
                f"{err['text']}{after}.", err["text"])

        if silent := _silent_rejection(sig):
            tgt = sig.get("target") or {}
            what = f'{tgt.get("role", "control")} "{tgt.get("name", "")}"'.replace(' ""', "")
            add(FAILED_REQ, what, f"After using {what} the server refused the request "
                f"({silent}) and the page did not say why.", silent)

        # --- layout problems measured from the page itself (phone-sized screens only) ---
        if 0 < sig.get("viewport_w", 0) <= 480:
            if sig.get("h_overflow"):
                add(OVERFLOW, "page wider than the phone screen",
                    "Content is wider than the screen, so the page needs sideways scrolling and "
                    "controls can be cut off.", "overflow")
            if len(sig.get("small_targets", [])) >= 2:
                names = ", ".join(f'"{n}"' for n in sig["small_targets"][:4])
                add(SMALL_TARGET, f"tap targets {names}",
                    f"Several controls ({names}) are smaller than 32px, too small to tap "
                    "reliably with a thumb.", "small-targets")

        # --- what the persona SAW (vision runs): one finding per kind per page ---
        for vis in sig.get("visual_issues", []):
            add(vis["kind"], vis["element"], vis["description"], vis["kind"])

        # --- a click that failed because something sits on top of the control (no vision needed:
        # the browser tells us which element intercepts the click) ---
        if "covered by another element" in (step.outcome or ""):
            tgt = sig.get("target") or {}
            what = f'{tgt.get("role", "control")} "{tgt.get("name", "")}"'.replace(' ""', "")
            covering = step.outcome.split("covered by another element:")[-1].strip()
            add(OBSCURED, what, f"The {what} could not be clicked because another element is on top "
                f"of it ({covering}).", OBSCURED)  # same key as the vision finding: one issue

        # --- the keyboard persona was stopped: a control only a mouse can reach ---
        if "the Tab key never reaches" in (step.outcome or ""):
            tgt = sig.get("target") or {}
            what = f'{tgt.get("role", "control")} "{tgt.get("name", "")}"'.replace(' ""', "")
            add(MOUSE_ONLY, what, f"The {what} cannot be reached with the Tab key, so it only "
                "works with a mouse or a finger.", what.lower())

        # --- unlabelled controls: listed with no accessible name ---
        for item in sig.get("unnamed", []):
            element, description = unnamed_finding(item)
            add(UNLABELLED, element, description, item["role"], context=item.get("context") or "")

        # --- error messages: vague, or pointing at something the user cannot see ---
        for alert in sig.get("alerts", []):
            if (page, alert) in seen_alerts:
                continue
            seen_alerts.add((page, alert))
            if not _ERRORISH.search(alert):  # status text ("Saved", "Notifications: on") is not an error
                continue
            kw = key_words(alert)
            if not kw:
                add(VAGUE_ERROR, f'error message "{alert}"',
                    f'The page says only "{alert}": it does not say which field is wrong or why.',
                    alert.lower())
                continue
            unseen = kw - set(sig.get("words", []))
            if unseen:
                add(HIDDEN_REQUIRED, f'required item named in the error "{alert}"',
                    f'The error "{alert}" mentions {", ".join(sorted(unseen))}, which is not '
                    "visible anywhere on the page.", "unseen:" + ",".join(sorted(unseen)))

        # --- silent failure: submit-like click, nothing changed, no message ---
        tgt = sig.get("target") or {}
        if (nxt and tgt.get("role") == "button" and _SUBMIT_LIKE.match(tgt.get("name", ""))
                and step.action.get("type") == "click" and step.outcome.startswith("ok")
                and _sig(nxt).get("content_fp") == sig.get("content_fp")
                and norm_page(nxt.url) == page and not _sig(nxt).get("alerts")):
            if sig.get("collapsed"):
                add(HIDDEN_REQUIRED, f'"{tgt["name"]}" button',
                    f'Pressing "{tgt["name"]}" did nothing and showed no message. A collapsed '
                    "section on the page may hide a required field.", "silent:" + tgt["name"].lower())
            else:
                add(VAGUE_ERROR, f'"{tgt["name"]}" button',
                    f'Pressing "{tgt["name"]}" did nothing and showed no message.',
                    "silent:" + tgt["name"].lower())

        # --- dead end: a page with nothing to click ---
        if sig.get("n_controls") == 0 and not sig.get("shadow_ui"):
            add(DEAD_END, "page with no links, buttons or fields",
                "The page has no links, buttons or fields, so there is no way forward or out "
                "except the browser's Back button.", "no-controls")

        # --- broken back navigation ---
        if step.action.get("type") == "go_back":
            # Back going nowhere is a site fault only if the persona has JUST arrived on this page
            # by following the site (click/type). Walking Back all the way to the first page, or
            # pressing it on the very first page, simply runs out of history.
            prev = steps[i - 1] if i else None
            moved_before = bool(prev and norm_page(prev.url) != page
                                and prev.action.get("type") != "go_back")
            if step.outcome.startswith("failed") and "no previous page" in step.outcome:
                if moved_before:
                    add(BROKEN_NAV, "browser Back",
                        "Going back leads nowhere: the page replaced its history entry.", "back-none")
            elif (nxt and nxt.url != step.url
                  and _sig(nxt).get("content_fp") == sig.get("content_fp")):
                add(BROKEN_NAV, "browser Back and tabs",
                    "Going back changed the address but not the content on screen.",
                    "back-same-content", at=nxt)

    found.extend(_data_loss(persona_run_id, steps))
    return found


# Wording that marks an alert as a problem report. Role=status regions also carry plain
# confirmations, which must not be judged as errors.
_ERRORISH = re.compile(
    r"\b(error|invalid|please|required|must|cannot|can't|couldn't|could not|failed|fail|wrong|"
    r"incorrect|not valid|too (?:short|long|weak)|enter|choose|select|unable|sorry|problem|oops|"
    r"denied|missing|422|400|500)\b", re.IGNORECASE)

# A page that says the task worked. Coming back to the form after seeing one is a fresh start
# ("subscribe another address"), not lost work.
_SUCCESS = re.compile(r"\b(thank you|thanks|success|successfully|confirmed|confirmation|"
                      r"order placed|all set|you are booked|subscribed|registered)\b", re.IGNORECASE)


def _reached_success(steps: list[Step]) -> bool:
    for s in steps:
        sig = _sig(s)
        if _SUCCESS.search(f'{sig.get("title", "")} {sig.get("text_excerpt", "")}'):
            return True
    return False


def _typed(steps: list[Step]):
    """Every (step index, step, field, text) typed, one field at a time or as a whole form."""
    for j, step in enumerate(steps):
        kind = step.action.get("type")
        if kind == "type":
            tgt = _sig(step).get("target") or {}
            if tgt.get("name"):
                yield j, step, tgt, step.action.get("text", "")
        elif kind == "fill_form":
            for f in _sig(step).get("fields", []):
                # A ticked box or chosen option is not typed text that can be lost.
                if f["ok"] and f["name"] and f["role"] not in ("checkbox", "radio"):
                    yield j, step, f, f["text"]


_REFUSAL = re.compile(r"\b(already|taken|exists|unavailable|sold out|fully booked|no longer|"
                      r"not available|not allowed|too many)\b", re.IGNORECASE)


def _silent_rejection(sig: dict) -> str | None:
    """The request the server refused without the page explaining it, if there is one."""
    record = sig.get("devtools") or {}
    refused = [r for r in record.get("requests", []) if r["status"] in REJECTED]
    if not refused:
        return None
    shown = record.get("text_added", []) + record.get("alerts", [])
    if any((_ERRORISH.search(line) or _REFUSAL.search(line)) and key_words(line)
           for line in shown):
        return None  # a message that names what is wrong
    return f'{refused[0]["method"]} {refused[0]["path"]} answered {refused[0]["status"]}'


def _reloaded_itself(steps: list[Step], page: str) -> bool:
    """The persona never left the page, but clicked a link there that loaded it again. Anyone
    who does that asked for a fresh page, so an empty form afterwards is not a fault."""
    return all(norm_page(s.url) == page for s in steps) and any(
        (_sig(s).get("target") or {}).get("role") == "link" for s in steps[:-1])


def _retyped(steps: list[Step], field: str, text: str) -> bool:
    """The persona put something else into the field in between, so its state is their doing."""
    return any(tgt["name"] == field and other != text for _, _, tgt, other in _typed(steps))


def _data_loss(persona_run_id: int, steps: list[Step]) -> list[Finding]:
    """The same text typed into the same field twice, after leaving and coming back."""
    out: list[Finding] = []
    typed: dict[tuple[str, str, str], int] = {}  # (page, field, text) -> step index
    for j, step, tgt, text in _typed(steps):
        key = (norm_page(step.url), tgt["name"], text)
        # Retyping the same text into a field that STILL holds it is just a hesitant user; data
        # was lost only if the field was empty again when the persona came back to it.
        refilled = "empty" in (tgt.get("state") or "empty")  # old rows have no state: assume empty
        if (key in typed and refilled and not _reached_success(steps[typed[key] : j])
                and not _reloaded_itself(steps[typed[key] + 1 : j + 1], key[0])
                and not _retyped(steps[typed[key] + 1 : j], tgt["name"], text)):
            i = typed[key]
            # The action that took the persona away from and back to the page caused the loss.
            cause = steps[i + 1] if i + 1 < j else step
            for k in range(i + 1, j + 1):
                if norm_page(steps[k].url) == key[0] and norm_page(steps[k - 1].url) != key[0]:
                    cause = steps[k - 1]
                    break
            ctgt = _sig(cause).get("target") or {}
            what = f'{ctgt.get("role", "control")} "{ctgt.get("name", "")}"'.replace(' ""', "")
            out.append(Finding(
                persona_run_id, cause.id, norm_page(cause.url), DATA_LOSS, what,
                f'Text typed into "{key[1]}" was lost after using {what}; the persona had to type '
                "it again.", what.lower()))
        typed[key] = j
    return out


# ---------- clustering + persistence ----------


def _severity(category: str, hits: int, total: int, struggled: bool) -> int:
    sev = BASE_SEVERITY.get(category, 2)
    if struggled:  # someone who hit it then failed the task
        sev += 1
    if total >= 2 and hits / total >= 0.75:
        sev += 1
    return max(1, min(4, sev))


def cluster_key(f: Finding) -> tuple[str, str, str]:
    """What makes two findings one issue. A broken script is one fault however many pages load
    it, and browsers name the page inside the message, which is taken out."""
    if f.category == CODE_ERROR:
        return "", f.category, re.sub(r"page at '[^']*'", "page", f.key)
    return f.page, f.category, f.key


def aggregate(db: Session, test_run_id: int, extra: list[Finding] | None = None) -> list[FrictionPoint]:
    """Detect, cluster, and (re)write the friction_points rows for a test run. Idempotent."""
    runs = db.scalars(select(PersonaRun).where(PersonaRun.test_run_id == test_run_id)).all()
    failed = {PersonaOutcome.gave_up, PersonaOutcome.blocked, PersonaOutcome.budget_exceeded}
    outcome_of = {r.id: r.outcome for r in runs}

    findings: list[Finding] = list(extra or [])
    for run in runs:
        steps = list(db.scalars(select(Step).where(Step.persona_run_id == run.id).order_by(Step.idx)))
        findings.extend(detect(run.id, steps))

    # Unlabelled controls of one role on one page are one issue ("the 3 toggles"), however many.
    clusters: dict[tuple[str, str, str], list[Finding]] = defaultdict(list)
    for f in findings:
        clusters[cluster_key(f)].append(f)

    db.execute(delete(FrictionPoint).where(FrictionPoint.test_run_id == test_run_id))
    points: list[FrictionPoint] = []
    for (_, category, _key), group in clusters.items():
        page = group[0].page
        personas = {f.persona_run_id for f in group}
        struggled = any(outcome_of.get(p) in failed for p in personas)
        first_per_persona = {f.persona_run_id: f for f in reversed(group)}  # earliest evidence
        head = group[0]
        element = head.element
        if category == UNLABELLED:
            contexts = sorted({f.extra.get("context", "") for f in group} - {""})
            if len(contexts) > 1:
                element = f"{len(contexts)} {head.key}s with no accessible name (near: " + "; ".join(
                    f'"{c}"' for c in contexts[:4]) + ")"
        points.append(FrictionPoint(
            test_run_id=test_run_id, page_url=page, element_desc=element, category=category,
            severity=_severity(category, len(personas), len(runs), struggled),
            description=head.description, persona_hits=len(personas),
            evidence_step_ids=[f.step_id for f in first_per_persona.values()],
        ))
    db.add_all(points)
    db.commit()
    return points
