"""What the agent remembers within one persona run: pages seen, recent actions and their
effects, and whether it is going in circles.

Loop detection is plain code on purpose. Asking the LLM "are you stuck?" costs tokens and small
models answer "no" almost every time.
"""

from dataclasses import dataclass, field

from app.agent.perception import Observation

# After this many identical actions / unchanged pages / failures in a row, the agent is stuck.
REPEAT_LIMIT = 3
NO_CHANGE_LIMIT = 4
FAILURE_LIMIT = 3
# Typing into one field this many times in a row, whatever the text, is going in circles.
RETYPE_LIMIT = 2


@dataclass
class HistoryItem:
    idx: int
    url: str
    action: str  # e.g. 'click button "Create account"'
    ok: bool
    message: str
    effect: str = "unknown"  # filled in by the NEXT observation
    field_key: str | None = None  # which field was typed into (None for other actions)


@dataclass
class Memory:
    visited: dict[str, int] = field(default_factory=dict)
    history: list[HistoryItem] = field(default_factory=list)
    _last_fingerprint: str | None = None
    _stuck_marker: int = 0  # history before this index is ignored (we already re-planned)

    def observe(self, obs: Observation) -> None:
        """Called at every perceive. Tells the previous action whether it changed anything."""
        self.visited[obs.url] = self.visited.get(obs.url, 0) + 1
        fp = obs.fingerprint()
        if self.history and self.history[-1].effect == "unknown":
            same = fp == self._last_fingerprint
            self.history[-1].effect = "nothing visibly changed" if same else "the page changed"
        self._last_fingerprint = fp

    def record(
        self, idx: int, url: str, action: str, ok: bool, message: str,
        field_key: str | None = None,
    ) -> None:
        self.history.append(HistoryItem(idx, url, action, ok, message, field_key=field_key))

    def overtyped(self, field_key: str) -> bool:
        """True once the latest actions were all typing into this field. Small models retype a
        field with new text forever after a rejected form; the changing text hides the loop
        from the "same action" check, and each keystroke "changes the page"."""
        last = self.history[-RETYPE_LIMIT:]
        return len(last) == RETYPE_LIMIT and all(h.field_key == field_key for h in last)

    def _recent(self) -> list[HistoryItem]:
        return self.history[self._stuck_marker :]

    def stuck_reason(self) -> str | None:
        recent = self._recent()
        last = recent[-REPEAT_LIMIT:]
        if len(last) == REPEAT_LIMIT and len({(h.url, h.action) for h in last}) == 1:
            return f"repeated the same action {REPEAT_LIMIT} times: {last[0].action}"
        last = recent[-FAILURE_LIMIT:]
        if len(last) == FAILURE_LIMIT and not any(h.ok for h in last):
            return f"{FAILURE_LIMIT} actions in a row failed"
        # Only judge items whose effect is known; the newest one is resolved at the next observe.
        known = [h for h in recent if h.effect != "unknown"][-NO_CHANGE_LIMIT:]
        unchanged = all(h.effect == "nothing visibly changed" for h in known)
        if len(known) == NO_CHANGE_LIMIT and unchanged:
            return f"{NO_CHANGE_LIMIT} actions in a row changed nothing on the page"
        return None

    def clear_stuck(self) -> None:
        self._stuck_marker = len(self.history)

    def summary(self, last_n: int = 6) -> str:
        if not self.history:
            return "Nothing done yet."
        lines = []
        for h in self.history[-last_n:]:
            outcome = h.message if not h.ok else h.effect
            lines.append(f"- step {h.idx + 1}: {h.action} -> {outcome}")
        pages = ", ".join(f"{u} (x{n})" for u, n in list(self.visited.items())[-5:])
        return "Recent actions:\n" + "\n".join(lines) + f"\nPages visited: {pages}"
