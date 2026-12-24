"""Does a finding happen again? Play the recorded steps back in a fresh browser, with no model.

This file only drives the browser and produces step records shaped like the originals.
app/analysis/replay_check.py compares them. Replay is only run on this computer's demo sites or
hosts the owner has marked as safe, because it repeats every submit.
"""

from types import SimpleNamespace
from urllib.parse import urlsplit

from playwright.async_api import Error as PlaywrightError
from pydantic import TypeAdapter

from app.agent.actions import execute
from app.agent.blockers import dismiss_overlay
from app.agent.browser import BrowserSession, robots_allows
from app.agent.perception import Element, Observation, perceive
from app.agent.prober import LOCAL_HOSTS
from app.core.config import Settings
from app.schemas.actions import Action, Click, FillForm, Type

_ACTION = TypeAdapter(Action)


def may_replay(url: str, safe_hosts: list[str]) -> bool:
    host = urlsplit(url).hostname or ""
    return host in LOCAL_HOSTS or host in safe_hosts


def find(obs: Observation, target: dict, old_id: int) -> Element | None:
    """The same control on the replayed page. Ids are numbering, so match by what it is."""
    same = [e for e in obs.elements
            if e.role == target.get("role") and e.name == target.get("name", "")]
    exact = [e for e in same if e.context == target.get("context", "")] or same
    return next((e for e in exact if e.id == old_id), exact[0] if exact else None)


def retarget(action: dict, signals: dict, obs: Observation) -> Action | None:
    """The recorded action with the ids of the replayed page, or None if a control is gone."""
    parsed = _ACTION.validate_python(action)
    if isinstance(parsed, Click | Type):
        element = find(obs, signals.get("target") or {}, parsed.id)
        return parsed.model_copy(update={"id": element.id}) if element else None
    if isinstance(parsed, FillForm):
        fields = signals.get("fields") or []
        if len(fields) != len(parsed.fields):
            return None
        values = []
        for value, field in zip(parsed.fields, fields, strict=True):
            element = find(obs, field, value.id)
            if not element:
                return None
            values.append(value.model_copy(update={"id": element.id}))
        return parsed.model_copy(update={"fields": values})
    return parsed


def _path(url: str) -> str:
    return urlsplit(url).path


async def replay(steps: list, start_url: str, settings: Settings) -> list:
    """Replayed step records, ending early at the first step that cannot be repeated."""
    done: list = []
    if not steps or not await robots_allows(start_url):
        return done
    async with BrowserSession(allow_private=settings.allow_private_targets) as browser:
        await browser.open(start_url)
        for step in steps:
            try:
                await dismiss_overlay(browser.page)
                obs = await perceive(browser.page)
                if _path(obs.url) != _path(step.url):
                    break
                kind = step.action.get("type")
                signals = step.signals or {}
                target, devtools = None, {}
                # A failed action (bad id, screen-reader block) never touched the page.
                touched = not step.outcome.startswith("failed")
                if kind in ("click", "type", "fill_form", "scroll", "go_back", "wait"):
                    action = retarget(step.action, signals, obs)
                    if action is None:
                        break
                    if isinstance(action, Click | Type):
                        target = obs.element(action.id)
                    if touched:
                        await browser.errors.start_action()
                        result = await execute(browser.page, action, settings)
                        devtools = await browser.errors.finish_action()
                        if not result.ok:
                            break
            except PlaywrightError:
                break
            done.append(SimpleNamespace(
                id=step.id, idx=step.idx, url=obs.url, action=step.action, outcome=step.outcome,
                signals=obs.signals(target) | {"errors": browser.errors.drain(),
                                               "devtools": devtools}))
    return done
