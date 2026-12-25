"""Playwright executors for the closed action set in schemas/actions.py.

Executors never raise for ordinary web trouble (element gone, not clickable, no history). They
return ActionResult(ok=False, message=...). That message goes back to the model as feedback, and
a failed action is itself usability evidence.
"""

import asyncio
import re
from dataclasses import dataclass

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Page

from app.core.config import Settings
from app.schemas.actions import (
    Action,
    Click,
    Done,
    FillForm,
    GiveUp,
    GoBack,
    Scroll,
    Type,
    Wait,
)

ACTION_TIMEOUT_MS = 3000


@dataclass
class ActionResult:
    ok: bool
    message: str
    fields: list[dict] | None = None  # fill_form only: what happened to each field


def _locator(page: Page, element_id: int):
    return page.locator(f'[data-fl-id="{element_id}"]')


async def _settle(page: Page) -> None:
    # A click may start a navigation. Wait briefly for it, but never fail if nothing loads.
    try:
        await page.wait_for_load_state("domcontentloaded", timeout=ACTION_TIMEOUT_MS)
    except PlaywrightError:
        pass
    await page.wait_for_timeout(300)  # let small JS updates (errors, tab switches) render


def _covering_element(error_text: str) -> str | None:
    """Playwright's call log names the element that 'intercepts pointer events'. A real person
    sees a banner or popup on top of the button, so we pass that fact on (shortened)."""
    for line in error_text.splitlines():
        if "intercepts pointer events" in line:
            snippet = re.sub(r"\s+", " ", line).strip(" -")
            return snippet.replace(" intercepts pointer events", "")[:140]
    return None


async def execute(page: Page, action: Action, settings: Settings) -> ActionResult:
    try:
        result = await _execute(page, action)
    except PlaywrightError as e:
        # First line only: Playwright's full message is a long call log.
        message = f"The browser could not do that: {str(e).splitlines()[0]}"
        covering = _covering_element(str(e))
        if covering and await _screen_reader_only(page, getattr(action, "id", None)):
            message = "That control only appears when reached with the keyboard."
        elif covering:  # Playwright found the control but something else sits on top of it
            message += f" It is covered by another element: {covering}"
        result = ActionResult(False, message)
    # Politeness / safety: a minimum pause between real browser actions.
    if isinstance(action, Click | Type | FillForm | Scroll | GoBack):
        await asyncio.sleep(settings.action_delay_seconds)
    return result


def form_result(results: list[tuple[int, "ActionResult"]]) -> "ActionResult":
    failed = [r.message for _, r in results if not r.ok]
    message = f"Filled {len(results) - len(failed)} of {len(results)} fields."
    return ActionResult(not failed, " ".join([message, *failed]),
                        fields=[{"id": i, "ok": r.ok} for i, r in results])


async def _fill(page: Page, element_id: int, text: str) -> ActionResult:
    loc = _locator(page, element_id)
    if await loc.count() == 0:
        return ActionResult(False, f"There is no element [{element_id}] on this page.")
    tag, kind = await loc.evaluate("e => [e.tagName.toLowerCase(), e.type || '']")
    if tag == "select":
        try:
            await loc.select_option(label=text, timeout=ACTION_TIMEOUT_MS)
        except PlaywrightError:
            return ActionResult(False, f"[{element_id}] has no option called '{text}'.")
    elif kind in ("checkbox", "radio"):
        await loc.set_checked(text.strip().lower() not in ("", "no", "off", "false"),
                              timeout=ACTION_TIMEOUT_MS)
    elif tag in ("input", "textarea"):
        await loc.fill(text, timeout=ACTION_TIMEOUT_MS)
    else:
        return ActionResult(False, f"[{element_id}] is not a text field; you cannot type in it.")
    return ActionResult(True, f"Typed into [{element_id}].")


async def _screen_reader_only(page: Page, element_id: int | None) -> bool:
    """A "skip to content" link is a dot until it has focus: covering it is no fault."""
    if element_id is None:
        return False
    loc = _locator(page, element_id)
    if await loc.count() == 0:
        return False
    box = await loc.bounding_box()
    return bool(box) and (box["width"] <= 2 or box["height"] <= 2)


async def _options(page: Page, element_id: int) -> str:
    """The choices of a dropdown, or "" for anything else."""
    loc = _locator(page, element_id)
    if await loc.count() == 0:
        return ""
    return await loc.evaluate(
        "e => e.tagName === 'SELECT' ? [...e.options].slice(0, 8).map(o => o.text).join(' | ') : ''")


async def _execute(page: Page, action: Action) -> ActionResult:
    if isinstance(action, Click) and (choices := await _options(page, action.id)):
        return ActionResult(True, f"[{action.id}] is a dropdown and clicking shows you nothing. To "
                            f"choose, use type with one of: {choices}.")
    if isinstance(action, Click):
        loc = _locator(page, action.id)
        if await loc.count() == 0:
            return ActionResult(False, f"There is no element [{action.id}] on this page.")
        await loc.click(timeout=ACTION_TIMEOUT_MS)
        await _settle(page)
        return ActionResult(True, f"Clicked [{action.id}].")

    if isinstance(action, Type):
        result = await _fill(page, action.id, action.text)
        if result.ok and action.enter:
            loc = _locator(page, action.id)
            if await loc.evaluate("e => e.tagName !== 'SELECT'"):
                await loc.press("Enter", timeout=ACTION_TIMEOUT_MS)
                await _settle(page)
                return ActionResult(True, f"Typed into [{action.id}] and pressed Enter.")
        return result

    if isinstance(action, FillForm):
        # One failed field must not stop the rest: each gets its own result.
        results = []
        for value in action.fields:
            try:
                results.append((value.id, await _fill(page, value.id, value.text)))
            except PlaywrightError as e:
                message = f"[{value.id}] could not be filled: {str(e).splitlines()[0]}"
                results.append((value.id, ActionResult(False, message)))
        return form_result(results)

    if isinstance(action, Scroll):
        await page.mouse.wheel(0, 600 if action.direction == "down" else -600)
        await page.wait_for_timeout(200)
        return ActionResult(True, f"Scrolled {action.direction}.")

    if isinstance(action, GoBack):
        # On the first page of a site there is nothing to go back to. Check the history length
        # first: going back and forward again would reload the page and wipe a half-filled form.
        if await page.evaluate("history.length") <= 2:  # about:blank + the first page
            return ActionResult(False, "There is no previous page to go back to.")
        before = page.url
        response = await page.go_back(timeout=ACTION_TIMEOUT_MS)
        if page.url == "about:blank":
            # The browser's first history entry is a blank page. A person on the first page of a
            # site has nowhere to go back to, so undo the move.
            await page.go_forward(timeout=ACTION_TIMEOUT_MS)
            return ActionResult(False, "There is no previous page to go back to.")
        # Playwright also returns None when only the #hash changed, so compare URLs to tell
        # "nothing to go back to" apart from "went back within the same page".
        if response is None and page.url == before:
            return ActionResult(False, "There is no previous page to go back to.")
        await _settle(page)
        return ActionResult(True, "Went back.")

    if isinstance(action, Wait):
        await asyncio.sleep(1.5)
        return ActionResult(True, "Waited a moment.")

    if isinstance(action, Done | GiveUp):
        return ActionResult(True, action.reason)

    raise AssertionError(f"unhandled action {action!r}")  # unreachable: Action is a closed union
