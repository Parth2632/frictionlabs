"""The agent loop as a LangGraph state machine.

    plan -> perceive -> handle_blockers -> decide -> act -> reflect --(not finished)--> perceive
                              \\--(CAPTCHA / login wall)--> END          \\--(finished)--> END

Every cycle is one "step". The graph itself knows nothing about databases or the CLI: it talks
to the outside world only through AgentDeps (page, llm, a record_step callback), which keeps it
easy to test with a scripted fake LLM.

Cookie banners are dismissed at the start of perceive; CAPTCHAs and login walls end the run as
"blocked" in handle_blockers. We never try to get past either.
"""

import base64
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from playwright.async_api import Page

from app.agent import prompts
from app.agent.actions import ActionResult, execute, form_result
from app.agent.blockers import detect_blocker, dismiss_overlay
from app.agent.devtools import ErrorLog
from app.agent.memory import Memory
from app.agent.perception import Observation, element_boxes, perceive
from app.core.config import Settings
from app.llm.client import LLMClient, LLMError, LLMResponse, LLMValidationError
from app.schemas.actions import (
    Action,
    Click,
    Decision,
    Done,
    FillForm,
    GiveUp,
    GoalCheck,
    GoBack,
    Plan,
    Scroll,
    Type,
    Wait,
)
from app.schemas.persona import PersonaSpec

MAX_OVERLAYS = 3


@dataclass
class StepRecord:
    """Everything we keep about one step. Mirrors the `steps` table."""

    idx: int
    url: str
    observation_summary: str
    subgoal: str | None
    intent: str | None
    action: dict
    outcome: str
    confusion: int
    confusion_reason: str | None
    screenshot_path: str | None
    tokens: int
    latency_ms: int
    signals: dict | None = None


@dataclass
class AgentDeps:
    page: Page
    llm: LLMClient
    settings: Settings
    spec: PersonaSpec
    goal: str
    strategy: str  # "persona_rules" | "baseline"
    step_budget: int
    record_step: Callable[[StepRecord], None]
    screenshot_dir: Path | None = None
    vision: bool = False  # send the screenshot to a multimodal model with every decision
    started: float = 0.0  # time.monotonic() at run start, for the wall-clock budget
    # Stores an entry without counting it as a step (the closing look at the last page).
    save_step: Callable[[StepRecord], None] | None = None
    drain_errors: Callable[[], list[dict]] = list  # DevTools errors since the last step
    recorder: ErrorLog | None = None  # records what each action did, for the detectors
    take_held: Callable[[], set[str]] = set  # sends held back since last asked


class AgentState(TypedDict, total=False):
    subgoals: list[str]
    memory: Memory
    observation: Observation
    previous: Observation | None  # the page before the last action
    boxes: list[dict]
    screenshot_path: str | None
    decision: Decision | None
    decision_error: str | None
    result: ActionResult | None
    step_count: int
    tokens: int  # whole run, including planning
    cycle_tokens: int  # this step only
    cycle_start: float
    replans: int
    done_reason: str | None  # done | give_up | blocked | budget_exceeded
    overlays: int  # cookie banners dismissed so far (capped, so a stubborn banner can't loop)
    dismissed_overlay: str | None
    final_reason: str
    devtools: dict  # what the last action did; never put into a prompt
    held: bool  # something was about to be sent to a site that is not safe


def describe_action(action: Action, obs: Observation) -> str:
    """Human-readable action used in memory and logs. Names the element, not just its id,
    because ids change on every page and are meaningless a step later."""

    def label(element_id: int) -> str:
        el = obs.element(element_id)
        return el.label() if el else f"[{element_id}] (not on page)"

    if isinstance(action, Click):
        return f"click {label(action.id)}"
    if isinstance(action, Type):
        return f'type "{action.text}" into {label(action.id)}'
    if isinstance(action, FillForm):
        return "fill form: " + ", ".join(
            f'"{v.text}" into {label(v.id)}' for v in action.fields)
    if isinstance(action, Scroll):
        return f"scroll {action.direction}"
    if isinstance(action, GoBack):
        return "go back"
    if isinstance(action, Wait):
        return "wait"
    if isinstance(action, Done):
        return f"done: {action.reason}"
    if isinstance(action, GiveUp):
        return f"give up: {action.reason}"
    raise AssertionError(action)


# Words a page uses to say something worked.
_CONFIRMS = re.compile(
    r"\b(thank you|thanks|you(?:'re| are) (?:subscribed|registered|all set|signed up)|success(?:fully)?|"
    r"confirmed|(?:has|have) been (?:saved|created|placed|sent|received|updated|booked|added))\b", re.I)


def confirmation(before: Observation | None, now: Observation) -> str | None:
    """A "that worked" message that the last action made appear. A small model reads past these
    and carries on, so code points at it."""
    if before is None:
        return None
    seen = {*before.alerts, *before.headings, *before.text.split("\n")}
    return next((line for line in [*now.alerts, *now.headings, *now.text.split("\n")]
                 if line not in seen and _CONFIRMS.search(line)), None)


async def _goal_finished(deps: "AgentDeps", obs: Observation, said: str) -> tuple[bool, list]:
    question = (f"A visitor wants to: {deps.goal}\n\nTheir last action made this appear: \"{said[:160]}\"\n"
                f"The page is now titled \"{obs.title}\" and reads:\n{obs.text[:600]}\n\n"
                "Has the visitor finished what they wanted to do? Say false if anything is still left "
                'to fill in, choose or confirm. Reply as JSON: {"finished": true} or {"finished": false}.')
    try:
        answer, calls = await deps.llm.complete_structured(
            [{"role": "user", "content": question}], GoalCheck, temperature=0.0, max_tokens=40)
    except LLMValidationError:
        return False, []
    return answer.finished, calls


def _pressed_a_control(action, obs: Observation) -> bool:
    """A button or the like, or Enter in a field: anything that acts on the page, not a link."""
    if isinstance(action, Type):
        return action.enter
    if isinstance(action, FillForm):
        return False  # filling fields presses nothing
    element = next((e for e in obs.elements if e.id == getattr(action, "id", None)), None)
    return element is not None and element.role != "link"


def _accessibility_block(
    action: Action, obs: Observation, spec: PersonaSpec
) -> ActionResult | None:
    """Trait -> behaviour, enforced in code: a screen-reader persona cannot operate a control that
    has no accessible name, and a keyboard-only one cannot use a control the Tab key skips,
    whatever the model decides. The failure is itself evidence."""
    if not isinstance(action, Click | Type):
        return None
    if spec.traits.accessibility_needs == "keyboard_only":
        el = obs.element(action.id)
        if el is not None and el.mouse_only:
            return ActionResult(False, "You use only the keyboard: the Tab key never reaches "
                                f"[{action.id}] ({el.role}).")
    if spec.traits.accessibility_needs != "screen_reader":
        return None
    el = obs.element(action.id)
    if el is not None and not el.name:
        return ActionResult(
            False,
            f"As a screen-reader user you cannot tell what [{action.id}] ({el.role}) does: "
            "it has no name, so you cannot use it.",
        )
    return None


def _unusable(action: FillForm, obs: Observation, spec: PersonaSpec) -> set[int]:
    """The fields of a form that a screen-reader persona cannot find: those with no name."""
    if spec.traits.accessibility_needs != "screen_reader":
        return set()
    return {v.id for v in action.fields if (el := obs.element(v.id)) and not el.name}


HIDDEN = "[hidden]"


def _secret(element) -> bool:
    """A password box: what goes into it must never be stored."""
    return bool(element) and "password" in element.state.split(", ")


def _stored_action(action: Action, obs: Observation) -> dict:
    """The action as it is saved, with anything typed into a password box blanked."""
    saved = action.model_dump()
    if isinstance(action, Type) and _secret(obs.element(action.id)):
        saved["text"] = HIDDEN
    if isinstance(action, FillForm):
        for value in saved["fields"]:
            if _secret(obs.element(value["id"])) and value.get("text"):
                value["text"] = HIDDEN
    return saved


def _form_fields(decision: Decision | None, obs: Observation, result: ActionResult) -> list[dict]:
    """What was typed into which field, stored with the step for the detectors."""
    if not decision or not isinstance(decision.action, FillForm):
        return []
    ok = {f["id"]: f["ok"] for f in result.fields or []}
    return [{"role": el.role, "name": el.name, "state": el.state,
             "text": HIDDEN if _secret(el) else v.text,
             "ok": ok.get(v.id, False)}
            for v in decision.action.fields if (el := obs.element(v.id))]


async def _fill_form(deps: "AgentDeps", action: FillForm, obs: Observation) -> ActionResult:
    skipped = _unusable(action, obs, deps.spec)
    usable = [v for v in action.fields if v.id not in skipped]
    results = []
    if usable:
        done = await execute(deps.page, action.model_copy(update={"fields": usable}), deps.settings)
        results = [(f["id"], ActionResult(f["ok"], "")) for f in done.fields or []]
    total = form_result(results + [(i, ActionResult(False, f"[{i}] has no name, so you cannot "
                                    "tell what it is for.")) for i in sorted(skipped)])
    if usable and not done.ok:
        total.message += " " + done.message
    return total


def _field_key(action: Action, obs: Observation) -> str | None:
    if isinstance(action, FillForm):
        return f"{obs.url}#form{sorted(v.id for v in action.fields)}"
    return f"{obs.url}#{action.id}" if isinstance(action, Type) else None


def _retype_block(action: Action, obs: Observation, memory: Memory) -> ActionResult | None:
    key = _field_key(action, obs)
    if key is None or not memory.overtyped(key):
        return None
    what = "this form" if isinstance(action, FillForm) else f"[{action.id}]"
    return ActionResult(
        False,
        f"You have already filled {what} several times. Leave it as it is: press the "
        "button that submits the form, or change a DIFFERENT field that may be wrong.",
    )


def _target(decision: Decision | None, obs: Observation):
    action = decision.action if decision else None
    return obs.element(action.id) if isinstance(action, Click | Type) else None


async def _screenshot_data_url(page: Page, saved_path: str | None) -> str:
    """The screenshot as a data URL. Reuses the file saved for the step report if there is one."""
    if saved_path and Path(saved_path).is_file():
        raw = Path(saved_path).read_bytes()
    else:
        raw = await page.screenshot()
    return "data:image/png;base64," + base64.b64encode(raw).decode()


def _tokens(calls: list[LLMResponse]) -> int:
    return sum(c.total_tokens for c in calls)


def build_graph(deps: AgentDeps):
    persona = prompts.persona_block(deps.spec, deps.strategy)

    async def plan(state: AgentState) -> dict[str, Any]:
        messages = [
            {"role": "system", "content": prompts.load("plan_v1", persona_block=persona)},
            {"role": "user", "content": f"Goal: {deps.goal}"},
        ]
        try:
            result, calls = await deps.llm.complete_structured(messages, Plan, max_tokens=600)
            subgoals, spent = result.subgoals, _tokens(calls)
        except LLMValidationError:
            # A plan is a nicety. If the model can't produce one, the goal itself is the plan.
            subgoals, spent = [deps.goal], 0
        return {"subgoals": subgoals, "tokens": state.get("tokens", 0) + spent}

    async def perceive_node(state: AgentState) -> dict[str, Any]:
        overlays, dismissed = state.get("overlays", 0), None
        if overlays < MAX_OVERLAYS:
            dismissed = await dismiss_overlay(deps.page)
            overlays += 1 if dismissed else 0
        obs = await perceive(deps.page)
        boxes = await element_boxes(deps.page, obs)  # measured with the screenshot, before acting
        state["memory"].observe(obs)
        idx = state["step_count"]
        shot = None
        if deps.screenshot_dir is not None:
            # Taken BEFORE acting: this is what the persona was looking at when it decided.
            deps.screenshot_dir.mkdir(parents=True, exist_ok=True)
            path = deps.screenshot_dir / f"{idx:03d}.png"
            await deps.page.screenshot(path=str(path))
            shot = str(path)
        return {
            "previous": state.get("observation"),
            "observation": obs,
            "screenshot_path": shot,
            "boxes": boxes,
            "cycle_start": time.monotonic(),
            "cycle_tokens": 0,
            "overlays": overlays,
            "dismissed_overlay": dismissed,
        }

    async def handle_blockers(state: AgentState) -> dict[str, Any]:
        blocker = detect_blocker(state["observation"], deps.goal)
        if blocker is None:
            return {}
        obs, idx = state["observation"], state["step_count"]
        signals = obs.signals() | {"blocker": blocker.kind}
        deps.record_step(
            StepRecord(
                idx=idx, url=obs.url, observation_summary=obs.summary(), subgoal=None,
                intent=None, action={"type": "blocked", "kind": blocker.kind},
                outcome=f"blocked: {blocker.reason}", confusion=0, confusion_reason=None,
                screenshot_path=state.get("screenshot_path"), tokens=0,
                latency_ms=int((time.monotonic() - state["cycle_start"]) * 1000),
                signals=signals,
            )
        )
        return {"step_count": idx + 1, "done_reason": "blocked", "final_reason": blocker.reason}

    async def decide(state: AgentState) -> dict[str, Any]:
        user = (
            f"GOAL: {deps.goal}\n"
            f"YOUR PLAN: {' -> '.join(state['subgoals'])}\n\n"
            f"WHAT YOU HAVE DONE SO FAR:\n{state['memory'].summary()}\n\n"
            f"CURRENT PAGE:\n{state['observation'].render()}\n\n"
        )
        check_calls = []
        if said := confirmation(state.get("previous"), state["observation"]):
            # A small model reads past a note in a long prompt, so it is asked on its own.
            finished, check_calls = await _goal_finished(deps, state["observation"], said)
            if finished:
                spent = _tokens(check_calls)
                why = f'The page says "{said[:120]}".'
                return {
                    "decision": Decision(intent="stop: the task is finished", confusion=0,
                                         subgoal=state["subgoals"][-1] if state["subgoals"] else "",
                                         action=Done(type="done", reason=why)),
                    "decision_error": None,
                    "tokens": state["tokens"] + spent,
                    "cycle_tokens": state["cycle_tokens"] + spent,
                }
            user += (f'NOTE: your last action made this appear: "{said[:120]}". If that means '
                     'your goal is finished, reply "done".\n\n')
        user += "Choose your next action. JSON only."
        vision_block = prompts.load("vision_v1") if deps.vision else ""
        user_content: str | list = user
        extra: dict[str, Any] = {}
        if deps.vision:
            image = await _screenshot_data_url(deps.page, state.get("screenshot_path"))
            user_content = [{"type": "text", "text": user},
                            {"type": "image_url", "image_url": {"url": image}}]
            extra = {"model": deps.settings.active_vision_model}
        messages = [
            {"role": "system", "content": prompts.load(
                "decide_v1", persona_block=persona, vision_block=vision_block)},
            {"role": "user", "content": user_content},
        ]
        try:
            decision, calls = await deps.llm.complete_structured(
                messages, Decision, temperature=0.3, max_tokens=1600 if deps.vision else 1000,
                **extra,
            )
            error = None
        except LLMValidationError as e:
            # Invalid output even after the client's one retry: count it as a failed step.
            decision, calls, error = None, [], str(e)
        # (Provider outages are LLMError but not LLMValidationError: they propagate and the
        # runner marks the whole run failed, since no persona can continue without a model.)
        spent = _tokens(calls + check_calls)
        return {
            "decision": decision,
            "decision_error": error,
            "tokens": state["tokens"] + spent,
            "cycle_tokens": state["cycle_tokens"] + spent,
        }

    async def act(state: AgentState) -> dict[str, Any]:
        decision = state["decision"]
        if decision is None:
            return {"result": ActionResult(False, "Your reply was not a valid action.")}
        blocked = _accessibility_block(
            decision.action, state["observation"], deps.spec
        ) or _retype_block(decision.action, state["observation"], state["memory"])
        if deps.recorder:
            await deps.recorder.start_action()
        deps.take_held()  # whatever the page sent on its own, before this action
        if blocked:
            result = blocked
        elif isinstance(decision.action, FillForm):
            result = await _fill_form(deps, decision.action, state["observation"])
        else:
            result = await execute(deps.page, decision.action, deps.settings)
        update: dict[str, Any] = {"result": result}
        update["devtools"] = await deps.recorder.finish_action() if deps.recorder else {}
        held = deps.take_held()
        # A submitted form, or a pressed button that made the page send. Following a link makes
        # the next page post its own analytics, which is not the persona sending anything.
        if "form" in held or ("script" in held and _pressed_a_control(decision.action,
                                                                      state["observation"])):
            # What the page does next is our doing, so the visit ends and none of it is judged.
            deps.drain_errors()
            why = "nothing was sent: this site is not marked safe, so the visit stopped before sending."
            update.update(result=ActionResult(False, why), devtools={}, done_reason="blocked",
                          final_reason=why, held=True)
            return update
        if isinstance(decision.action, Done):
            update.update(done_reason="done", final_reason=decision.action.reason)
        elif isinstance(decision.action, GiveUp):
            update.update(done_reason="give_up", final_reason=decision.action.reason)
        return update

    async def reflect(state: AgentState) -> dict[str, Any]:
        memory, obs = state["memory"], state["observation"]
        decision, result = state["decision"], state["result"]
        idx = state["step_count"]
        update: dict[str, Any] = {"step_count": idx + 1}

        action_text = describe_action(decision.action, obs) if decision else "invalid reply"
        field_key = _field_key(decision.action, obs) if decision else None
        memory.record(idx, obs.url, action_text, result.ok, result.message, field_key)

        done_reason = state.get("done_reason")
        if not done_reason:
            done_reason, final_reason = _budget_hit(state, deps, idx + 1)
            if done_reason:
                update.update(done_reason=done_reason, final_reason=final_reason)

        replan_tokens = 0
        if not done_reason:
            stuck = memory.stuck_reason()
            if stuck and state["replans"] < deps.spec.max_replans():
                subgoals, replan_tokens = await _replan(state, deps, persona, stuck)
                update.update(
                    subgoals=subgoals,
                    replans=state["replans"] + 1,
                    tokens=state["tokens"] + replan_tokens,
                )
                memory.clear_stuck()
            elif stuck:
                update.update(
                    done_reason="give_up", final_reason=f"Stuck: {stuck}; out of patience."
                )

        tokens_this_cycle = state["cycle_tokens"] + replan_tokens
        deps.record_step(
            StepRecord(
                idx=idx,
                url=obs.url,
                observation_summary=obs.summary(),
                subgoal=decision.subgoal if decision else None,
                intent=decision.intent if decision else None,
                action=_stored_action(decision.action, obs) if decision else {"type": "invalid"},
                outcome=("blocked: " if state.get("held") else "ok: " if result.ok else "failed: ")
                + result.message
                if decision
                else f"failed: {state['decision_error']}",
                confusion=decision.confusion if decision else 0,
                confusion_reason=decision.confusion_reason if decision else None,
                screenshot_path=state.get("screenshot_path"),
                tokens=tokens_this_cycle,
                latency_ms=int((time.monotonic() - state["cycle_start"]) * 1000),
                signals=obs.signals(_target(decision, obs))
                | {"boxes": state.get("boxes", []),
                   "fields": _form_fields(decision, obs, result),
                   "dismissed_overlay": state.get("dismissed_overlay"),
                   "errors": deps.drain_errors(),
                   "devtools": state.get("devtools", {}),
                   "expect": decision.expect if decision else ""}
                | ({"visual_issues": [v.model_dump() for v in decision.visual_issues]}
                   if decision and decision.visual_issues else {}),
            )
        )
        return update

    def route(state: AgentState) -> str:
        return END if state.get("done_reason") else "perceive"

    def after_blockers(state: AgentState) -> str:
        return END if state.get("done_reason") else "decide"

    graph = StateGraph(AgentState)
    graph.add_node("plan", plan)
    graph.add_node("perceive", perceive_node)
    graph.add_node("handle_blockers", handle_blockers)
    graph.add_node("decide", decide)
    graph.add_node("act", act)
    graph.add_node("reflect", reflect)
    graph.add_edge(START, "plan")
    graph.add_edge("plan", "perceive")
    graph.add_edge("perceive", "handle_blockers")
    graph.add_conditional_edges("handle_blockers", after_blockers, {"decide": "decide", END: END})
    graph.add_edge("decide", "act")
    graph.add_edge("act", "reflect")
    graph.add_conditional_edges("reflect", route, {"perceive": "perceive", END: END})
    return graph.compile()


def _budget_hit(state: AgentState, deps: AgentDeps, steps_done: int) -> tuple[str | None, str]:
    if steps_done >= deps.step_budget:
        return "budget_exceeded", f"Used all {deps.step_budget} steps this persona will spend."
    if state["tokens"] >= deps.settings.max_tokens_per_run:
        return "budget_exceeded", "Token budget for the run is used up."
    if time.monotonic() - deps.started >= deps.settings.max_run_seconds:
        return "budget_exceeded", "Wall-clock budget for the run is used up."
    return None, ""


async def _replan(
    state: AgentState, deps: AgentDeps, persona: str, stuck: str
) -> tuple[list[str], int]:
    """Ask for a different route. Returns (subgoals, tokens spent). If replanning fails the old
    plan is kept; the stuck detector will fire again and eventually the persona gives up."""
    user = (
        f"GOAL: {deps.goal}\nOLD PLAN: {' -> '.join(state['subgoals'])}\n"
        f"PROBLEM: you {stuck}.\n\nWHAT YOU HAVE DONE:\n{state['memory'].summary()}\n\n"
        f"CURRENT PAGE:\n{state['observation'].render()}"
    )
    messages = [
        {"role": "system", "content": prompts.load("replan_v1", persona_block=persona)},
        {"role": "user", "content": user},
    ]
    subgoals, spent = state["subgoals"], 0
    try:
        plan, calls = await deps.llm.complete_structured(messages, Plan, max_tokens=600)
        subgoals, spent = plan.subgoals, _tokens(calls)
    except LLMError:
        pass
    return subgoals, spent
