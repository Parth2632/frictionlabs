"""A scripted stand-in for LLMClient, so agent tests are fast, free and deterministic."""

import re

from app.llm.client import LLMResponse
from app.schemas.actions import Click, Decision, Done, GiveUp, Plan, Scroll, Type


def _resp() -> LLMResponse:
    return LLMResponse(
        text="", provider="fake", model="fake", prompt_tokens=100, completion_tokens=20
    )


def _find(text: str, role_pattern: str, name: str | None) -> int:
    label = r'\(unnamed\)' if name is None else f'"{re.escape(name)}"'
    m = re.search(rf"\[(\d+)\] {role_pattern} {label}", text)
    assert m, f"no element {role_pattern} {name!r} in the observation"
    return int(m.group(1))


def decision(action, confusion=0, reason="") -> Decision:
    return Decision(subgoal="s", intent="i", action=action, confusion=confusion,
                    confusion_reason=reason)


# Each helper returns a function that looks up the element id in the CURRENT observation,
# exactly like the real model has to.
def click(name, role=r"\S+"):
    return lambda obs: decision(Click(type="click", id=_find(obs, role, name)))


def click_unnamed():
    return lambda obs: decision(Click(type="click", id=_find(obs, r"\S+", None)), confusion=2,
                                reason="no label")


def type_into(name, text):
    return lambda obs: decision(Type(type="type", id=_find(obs, r"\S+", name), text=text))


def scroll(direction):
    return decision(Scroll(type="scroll", direction=direction))


def done(reason="goal reached"):
    return decision(Done(type="done", reason=reason))


def give_up(reason="cannot continue"):
    return decision(GiveUp(type="give_up", reason=reason))


class FakeLLM:
    primary_model = "fake-model"

    def __init__(self, script):
        self.models_used: list[str] = []
        self.script = list(script)  # Decision | callable(observation_text) | Exception
        self.plans = 0
        self.finished = False  # the answer to "is the task finished?"
        self.goal_checks = []
        self.calls = []  # (messages, kwargs) of every decision call, for assertions

    async def complete_structured(self, messages, schema, **kwargs):
        if schema.__name__ == "AnalystOutput":  # the optional LLM analyst: find nothing
            return schema(), [_resp()]
        if schema is Plan:
            self.plans += 1
            return Plan(subgoals=["first", "second"]), [_resp()]
        if schema.__name__ == "GoalCheck":
            self.goal_checks.append(messages)
            return schema(finished=self.finished), [_resp()]
        # Once the script runs out, the last item repeats (handy for loop tests).
        self.calls.append((messages, kwargs))
        item = self.script.pop(0) if len(self.script) > 1 else self.script[0]
        if isinstance(item, Exception):
            raise item
        if callable(item):
            content = messages[-1]["content"]
            if isinstance(content, list):  # vision call: the text is the first part
                content = content[0]["text"]
            item = item(content)
        return item, [_resp()]

    async def aclose(self):
        pass
