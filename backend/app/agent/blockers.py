"""Generic handling of things that sit between a persona and the goal but are not the goal.

- Cookie banners / consent dialogs: dismissed automatically (a real user would click through them
  too, and they would otherwise eat the step budget). Privacy-first: we pick "reject/necessary
  only" when offered, never "accept all" unless that is the only way through.
- Login walls, CAPTCHAs and bank card forms: we NEVER go past these. The persona run ends as
  "blocked" and the wall itself is logged as a friction point. This is checked in code, before the
  model sees the page, so it does not depend on the model obeying a prompt.

Everything here works from the page's own text and roles: no site-specific selectors.
"""

import re
from dataclasses import dataclass

from playwright.async_api import Page

from app.agent.perception import Observation

# Preference order: the first matching label wins.
_DISMISS_LABELS = [
    r"^(reject|decline|deny)( all| non-essential| optional)?( cookies)?$",
    r"^(only |use )?(necessary|essential|required)( cookies)?( only)?$",
    r"^(no,? thanks|not now|maybe later|dismiss|close|got it|ok(ay)?)$",
    r"^(accept|agree|allow)( all)?( cookies)?$|^i (agree|accept)$",
]

_CAPTCHA = re.compile(
    r"captcha|verify (that )?you are (a )?human|i'?m not a robot|are you a robot|"
    r"security check|unusual traffic",
    re.IGNORECASE,
)
_LOGIN_BUTTON = re.compile(r"^(log ?in|sign ?in)\b", re.IGNORECASE)
_GOAL_IS_AUTH = re.compile(r"log ?in|sign ?in|authenticate", re.IGNORECASE)

# Runs in the page: finds visible clickable things INSIDE a banner/dialog container.
_OVERLAY_JS = """
() => {
  const visible = (el) => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const containers = [...document.querySelectorAll(
    '[role=dialog],[aria-modal=true],[id*=cookie i],[class*=cookie i],[id*=consent i],' +
    '[class*=consent i],[id*=gdpr i],[class*=gdpr i]')].filter(visible);
  const out = [];
  containers.forEach((c, ci) => {
    c.querySelectorAll('button,a[href],[role=button],input[type=button],input[type=submit]').forEach((b, bi) => {
      if (!visible(b)) return;
      const label = (b.getAttribute('aria-label') || b.innerText || b.value || '').replace(/\\s+/g, ' ').trim();
      if (!label || label.length > 40) return;
      b.setAttribute('data-fl-overlay', ci + '-' + bi);
      out.push({ label, key: ci + '-' + bi });
    });
  });
  return out;
}
"""


@dataclass
class Blocker:
    kind: str  # "captcha" | "login_wall" | "payment_form"
    reason: str


async def dismiss_overlay(page: Page) -> str | None:
    """Click through one cookie banner / consent dialog if present. Returns what was clicked."""
    candidates = await page.evaluate(_OVERLAY_JS)
    for pattern in _DISMISS_LABELS:
        for c in candidates:
            if re.search(pattern, c["label"], re.IGNORECASE):
                try:
                    await page.locator(f'[data-fl-overlay="{c["key"]}"]').click(timeout=2000)
                    await page.wait_for_timeout(300)
                    return c["label"]
                except Exception:  # noqa: BLE001  (a banner that fights back is not worth a crash)
                    return None
    return None


def detect_blocker(obs: Observation, goal: str) -> Blocker | None:
    """A CAPTCHA or card form anywhere, or a login wall when the goal is not about logging in."""
    if obs.card_field:
        return Blocker("payment_form", "The page asks for bank card details.")

    haystack = " ".join([obs.title, obs.text, *obs.headings, *obs.alerts])
    if _CAPTCHA.search(haystack):
        return Blocker("captcha", "The page asks to prove you are human (CAPTCHA).")

    has_password = any(e.role == "textbox" and "password" in e.name.lower() for e in obs.elements)
    # Only a BUTTON counts: a signup form often has a "Log in" link, but a login wall has a
    # "Log in" button next to a password field.
    login_button = any(e.role == "button" and _LOGIN_BUTTON.search(e.name) for e in obs.elements)
    if has_password and login_button and not _GOAL_IS_AUTH.search(goal):
        return Blocker("login_wall", "The page requires logging in with an existing account.")
    return None
