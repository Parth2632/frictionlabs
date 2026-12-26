"""Perception: turn the live page into a compact text observation (target: under ~3k tokens).

The agent never sees HTML, selectors or screenshots, only what a person could read: visible
text, and a numbered list of interactive things with their accessible names. This is what makes
the agent site-agnostic, and it is also why "unnamed" controls show up as real findings.

Two deliberate details:
- Ids (data-fl-id) are re-assigned on every observation and old ones are removed, so a stale id
  can never silently point at a different element.
- We never read data-bug-id (the planted-bug markers in the benchmark sites), so the agent
  cannot cheat. tests/test_perception.py enforces this.
"""

import hashlib
from dataclasses import dataclass, field

from playwright.async_api import Page

from app.analysis.charges import money_lines
from app.analysis.textutil import words

MAX_ELEMENTS = 80
MAX_TEXT_CHARS = 1500

# Runs inside the page. Kept as one self-contained function so it works on any site.
_COLLECT_JS = """
(limits) => {
  document.querySelectorAll('[data-fl-id]').forEach(e => e.removeAttribute('data-fl-id'));

  const SELECTOR = [
    'a[href]', 'button', 'input:not([type=hidden])', 'select', 'textarea', 'summary',
    '[role=button]', '[role=link]', '[role=tab]', '[role=switch]', '[role=checkbox]',
    '[role=radio]', '[role=menuitem]', '[role=option]', '[contenteditable=true]',
  ].join(',');

  const clean = (s) => (s || '').replace(/\\s+/g, ' ').trim();

  // Skip anything a person cannot see or use. display:none has no layout box, but Chrome still
  // reports a box for content inside a CLOSED <details>, so that case is checked explicitly
  // (the <summary> itself stays visible).
  const inClosedDetails = (el) => {
    for (let p = el.parentElement; p; p = p.parentElement) {
      if (p.tagName === 'DETAILS' && !p.open && !(el.tagName === 'SUMMARY' && el.parentElement === p)) return true;
    }
    return false;
  };
  const visible = (el) => {
    if (inClosedDetails(el)) return false;
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none';
  };

  // Simplified accessible-name computation: aria-labelledby, aria-label, <label>, then content.
  const nameOf = (el) => {
    const tag = el.tagName.toLowerCase();
    const type = (el.getAttribute('type') || '').toLowerCase();
    const by = el.getAttribute('aria-labelledby');
    if (by) {
      const t = clean(by.split(/\\s+/).map(id => (document.getElementById(id) || {}).textContent).join(' '));
      if (t) return t;
    }
    const al = clean(el.getAttribute('aria-label'));
    if (al) return al;
    if (el.labels && el.labels.length) {
      const t = clean([...el.labels].map(l => l.textContent).join(' '));
      if (t) return t;
    }
    if (tag === 'input' && ['submit', 'button', 'reset'].includes(type)) return clean(el.value);
    if (tag === 'input' && type === 'image') return clean(el.getAttribute('alt'));
    if (!['input', 'select', 'textarea'].includes(tag)) {
      const t = clean(el.textContent);
      if (t) return t;
      const img = el.querySelector('img[alt]');
      if (img && clean(img.getAttribute('alt'))) return clean(img.getAttribute('alt'));
      // An icon inside can carry the name, as a screen reader would hear it.
      const inner = el.querySelector('[aria-label], [title], svg > title');
      const said = inner && clean(inner.getAttribute('aria-label') || inner.getAttribute('title') || inner.textContent);
      if (said) return said;
    }
    const title = clean(el.getAttribute('title'));
    if (title) return title;
    return clean(el.getAttribute('placeholder'));
  };

  const roleOf = (el) => {
    const explicit = el.getAttribute('role');
    if (explicit) return explicit;
    const tag = el.tagName.toLowerCase();
    const type = (el.getAttribute('type') || 'text').toLowerCase();
    if (tag === 'a') return 'link';
    if (tag === 'button') return 'button';
    if (tag === 'summary') return 'disclosure';
    if (tag === 'select') return 'dropdown';
    if (tag === 'textarea') return 'textbox';
    if (tag === 'input') {
      if (['checkbox', 'radio'].includes(type)) return type;
      if (['submit', 'button', 'reset', 'image'].includes(type)) return 'button';
      return 'textbox';
    }
    return 'generic';
  };

  const stateOf = (el) => {
    const tag = el.tagName.toLowerCase();
    const type = (el.getAttribute('type') || 'text').toLowerCase();
    const s = [];
    if (el.disabled) s.push('disabled');
    if (tag === 'input' && type === 'password') s.push('password');
    if (el.required || el.getAttribute('aria-required') === 'true') s.push('required');
    if (tag === 'input' && ['checkbox', 'radio'].includes(type)) s.push(el.checked ? 'checked' : 'unchecked');
    const ac = el.getAttribute('aria-checked');
    if (ac !== null) s.push(ac === 'true' ? 'on' : 'off');
    const sel = el.getAttribute('aria-selected');
    if (sel !== null) s.push(sel === 'true' ? 'selected' : 'not selected');
    if (tag === 'summary') s.push(el.parentElement && el.parentElement.open ? 'expanded' : 'collapsed');
    if (tag === 'select') {
      const opts = [...el.options].slice(0, 8).map(o => o.text).join(' | ');
      s.push('selected: ' + (el.selectedOptions[0] ? el.selectedOptions[0].text : '') + '; options: ' + opts);
    } else if (['input', 'textarea'].includes(tag) && !['checkbox', 'radio', 'submit', 'button', 'reset', 'image'].includes(type)) {
      if (!el.value) s.push('empty');
      else if (type === 'password') s.push('filled, ' + el.value.length + ' characters (hidden)');
      else s.push('value: "' + el.value.slice(0, 40) + '"');
    }
    return s.join(', ');
  };

  // For controls with no name, the nearby text is the only clue a reader (or a report) has about
  // WHICH control it is: the text before it (a label, a heading) and the text right after it.
  const nearText = (el) => {
    let before = '';
    for (let n = el, up = 0; up < 4 && n && !before; up++, n = n.parentElement) {
      for (let s = n.previousElementSibling; s && !before; s = s.previousElementSibling) before = clean(s.innerText).slice(0, 50);
    }
    const after = el.nextElementSibling ? clean(el.nextElementSibling.innerText).slice(0, 40) : '';
    return [before, after].filter(Boolean).join(' / ');
  };

  // Hidden from screen readers AND from the keyboard on purpose: a mouse-only duplicate of a
  // named control (an invisible overlay on a tile). Listing it would report it as unnamed.
  const duplicate = (el) => el.tabIndex < 0 && el.closest('[aria-hidden="true"]');
  // Both lists are cut to a limit, so what is on screen or below goes first. Without this,
  // scrolling a long page shows the same menu again and the persona never sees anything new.
  const scrolled = window.scrollY > 20;
  const passed = (el) => scrolled && el.getBoundingClientRect().bottom < 0;
  const all = [...document.querySelectorAll(SELECTOR)].filter(el => visible(el) && !duplicate(el));
  const found = [...all.filter(el => !passed(el)), ...all.filter(passed)];
  const elements = found.slice(0, limits.maxElements).map((el, i) => {
    el.setAttribute('data-fl-id', String(i + 1));
    const name = nameOf(el);
    // A control the Tab key never reaches. Tabs, menu items and options are left out: the arrow
    // keys move between those, so a tab index of -1 is correct for them.
    const role = roleOf(el);
    const mouse_only = ['button', 'link', 'switch', 'checkbox'].includes(role) && el.tabIndex < 0 && !el.disabled;
    return { id: i + 1, role, name, state: stateOf(el), context: name ? '' : nearText(el), mouse_only };
  });

  // Fields that ask for bank card details. The run stops there (see blockers.py).
  const cardField = [...document.querySelectorAll('input:not([type=hidden]),select')].filter(visible).some(el => {
    if ((el.getAttribute('autocomplete') || '').includes('cc-')) return true;
    const label = [nameOf(el), el.name, el.id, el.getAttribute('placeholder')].join(' ');
    if (/gift|loyalty|member|library/i.test(label)) return false;
    return /card[\\s_-]*(number|num\\b|no\\b)|\\bcc[\\s_-]?num|\\b(cvv|cvc)2?\\b/i.test(label);
  });

  const shown = (sel) => [...document.querySelectorAll(sel)].filter(visible).map(e => clean(e.innerText));
  let lines = (document.body.innerText || '').split('\\n').map(clean).filter(Boolean);
  if (scrolled) {
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    const ahead = [];
    for (let n = walker.nextNode(); n; n = walker.nextNode()) {
      const el = n.parentElement;
      if (clean(n.textContent) && el.tagName !== 'SCRIPT' && el.tagName !== 'STYLE' && visible(el) && !passed(el)) {
        ahead.push(clean(n.textContent));
      }
    }
    lines = ahead;
  }
  const maxY = document.documentElement.scrollHeight - window.innerHeight;
  let scroll = 'page fits on screen';
  if (maxY > 20) scroll = window.scrollY < 20 ? 'at top, more below' : window.scrollY >= maxY - 20 ? 'at bottom' : 'in the middle';

  // Layout metrics for the mobile checks. Tap targets under 32 CSS px are hard to hit with a
  // thumb (WCAG 2.2 says 24 minimum, platform guides say 44+). Checkboxes/radios are skipped:
  // their tiny native box is paired with a larger label.
  // A phone browser zooms OUT when a page is wider than the screen, which makes innerWidth grow
  // to match the page. The device's real screen width is what a person is looking at.
  const deviceW = Math.min(screen.width, window.innerWidth);
  // Only meaningful for a thumb: a mouse pointer can hit a 24px target fine.
  const small = deviceW > 480 ? [] : elements.filter((e, i) => {
    const el = found[i];
    if (['checkbox', 'radio'].includes(e.role) || el.tagName === 'SUMMARY') return false;
    const r = el.getBoundingClientRect();
    // Small in both directions: a wide text link is easy to hit even if it is only 20px tall.
    return r.width > 0 && Math.min(r.width, r.height) < 32 && r.width * r.height < 1600;
  }).map(e => e.name || e.role).slice(0, 6);

  return {
    card_field: cardField,
    // Controls inside shadow DOM are not listed, so "nothing to click" cannot be claimed.
    shadow_ui: !elements.length && [...document.querySelectorAll('*')].some(e => e.shadowRoot && e.shadowRoot.querySelector(SELECTOR)),
    h_overflow: document.documentElement.scrollWidth > deviceW + 2,
    small_targets: small,
    viewport_w: deviceW,
    url: location.href,
    title: document.title,
    headings: shown('h1,h2,h3').filter(Boolean).slice(0, 8),
    alerts: shown('[role=alert],[role=status]').filter(Boolean).slice(0, 5),
    text: lines.join('\\n').slice(0, limits.maxText),
    full_text: lines.join('\\n').slice(0, 8000),
    elements,
    omitted: Math.max(0, found.length - elements.length),
    scroll,
  };
}
"""


@dataclass
class Element:
    id: int
    role: str
    name: str
    state: str
    context: str = ""  # nearby text; only filled for unnamed controls
    mouse_only: bool = False  # the Tab key never reaches it

    def label(self) -> str:
        """Short human description used in memory and logs, e.g. button "Create account"."""
        return f'{self.role} "{self.name}"' if self.name else f"{self.role} (unnamed)"

    def render(self) -> str:
        line = f"[{self.id}] {self.label()}"
        return f"{line} ({self.state})" if self.state else line


@dataclass
class Observation:
    url: str
    title: str
    headings: list[str]
    alerts: list[str]
    text: str
    elements: list[Element]
    omitted: int = 0
    scroll: str = ""
    h_overflow: bool = False  # page is wider than the screen (needs sideways scrolling)
    small_targets: list[str] = field(default_factory=list)
    viewport_w: int = 0
    card_field: bool = False  # the page asks for bank card details
    shadow_ui: bool = False  # controls exist that this view cannot list
    _by_id: dict[int, Element] = field(default_factory=dict, repr=False)
    full_text: str = ""  # everything on screen, for the detectors; never put in a prompt

    def __post_init__(self):
        self._by_id = {e.id: e for e in self.elements}

    def element(self, element_id: int) -> Element | None:
        return self._by_id.get(element_id)

    def render(self) -> str:
        parts = [f"URL: {self.url}", f"TITLE: {self.title}"]
        if self.headings:
            parts.append("HEADINGS: " + " | ".join(self.headings))
        if self.alerts:
            parts.append("ALERTS: " + " | ".join(self.alerts))
        parts.append(f"SCROLL: {self.scroll}")
        parts.append("VISIBLE TEXT:\n" + (self.text or "(none)"))
        parts.append("THINGS YOU CAN INTERACT WITH:")
        parts.extend(e.render() for e in self.elements)
        if not self.elements:
            parts.append("(nothing: this page has no links, buttons or fields)")
        if self.omitted:
            parts.append(f"... and {self.omitted} more not shown")
        return "\n".join(parts)

    def summary(self) -> str:
        """One line stored with each step; the full text is too big to keep for every step."""
        heads = "; ".join(self.headings[:2])
        unnamed = sum(1 for e in self.elements if not e.name)
        return (
            f"{self.title} | {heads} | {len(self.elements)} controls ({unnamed} unnamed)"
            + (f" | alerts: {'; '.join(self.alerts)}" if self.alerts else "")
        )

    def content_fingerprint(self) -> str:
        """Like fingerprint() but ignoring the URL: equal content under a different URL means
        navigation changed the address bar and nothing else."""
        body = self.render().split("\n", 1)[1]
        return hashlib.sha1(body.encode()).hexdigest()[:12]

    def _text_without_alerts(self) -> str:
        text = self.text
        for alert in self.alerts:
            text = text.replace(alert, " ")
        return text

    def signals(self, target: "Element | None" = None) -> dict:
        """Compact, machine-readable facts about this page, stored with the step. The
        aggregator detects friction from these, not from the model's own opinion."""
        return {
            "fp": self.fingerprint(),
            "content_fp": self.content_fingerprint(),
            "title": self.title,
            "alerts": self.alerts,
            "controls": [e.name for e in self.elements if e.name][:60],
            "unnamed": [{"role": e.role, "context": e.context} for e in self.elements if not e.name],
            "collapsed": any("collapsed" in e.state for e in self.elements),
            "n_controls": len(self.elements),
            "shadow_ui": self.shadow_ui,
            "h_overflow": self.h_overflow,
            "small_targets": self.small_targets,
            "viewport_w": self.viewport_w,
            # Everything a person could read on the page EXCEPT the alerts themselves, so the
            # detectors can ask "does this error mention something that is not on the page?".
            "words": sorted(words(self._text_without_alerts() + " " + " ".join(self.headings)
                                  + " " + " ".join(e.name for e in self.elements)))[:300],
            "text_excerpt": self._text_without_alerts()[:300],
            "money_words": sorted(words(self.full_text))[:1500],
            "money": money_lines(self.full_text or self.text, tuple(
                e.name for e in self.elements
                if e.role in ("checkbox", "radio") and "unchecked" in e.state))[:30],
            "target": {"role": target.role, "name": target.name, "context": target.context,
                       "state": target.state}
            if target
            else None,
        }

    def fingerprint(self) -> str:
        """Changes whenever anything a person could notice changes (url, text, fields)."""
        return hashlib.sha1(self.render().encode()).hexdigest()[:12]


async def _ask_browser_for_names(page: Page, elements: list[dict]) -> None:
    """Our script only knows the common ways of naming a control. Before calling one unnamed, ask
    Chrome what name it would give a screen reader: a nested aria-label, an SVG title, etc."""
    unnamed = [e for e in elements if not e["name"]]
    if not unnamed:
        return
    cdp = await page.context.new_cdp_session(page)
    try:
        for e in unnamed:
            found = await cdp.send("Runtime.evaluate", {
                "expression": f"document.querySelector('[data-fl-id=\\'{e['id']}\\']')"})
            node = found["result"].get("objectId")
            if not node:
                continue
            tree = await cdp.send("Accessibility.getPartialAXTree",
                                  {"objectId": node, "fetchRelatives": False})
            name = " ".join(str(tree["nodes"][0].get("name", {}).get("value", "")).split())
            if name:
                e["name"], e["context"] = name, ""
    finally:
        await cdp.detach()


async def perceive(page: Page) -> Observation:
    raw = await page.evaluate(_COLLECT_JS, {"maxElements": MAX_ELEMENTS, "maxText": MAX_TEXT_CHARS})
    await _ask_browser_for_names(page, raw["elements"])
    return Observation(
        url=raw["url"],
        title=raw["title"],
        headings=raw["headings"],
        alerts=raw["alerts"],
        text=raw["text"],
        elements=[Element(**e) for e in raw["elements"]],
        omitted=raw["omitted"],
        scroll=raw["scroll"],
        h_overflow=raw["h_overflow"],
        small_targets=raw["small_targets"],
        viewport_w=raw["viewport_w"],
        card_field=raw["card_field"], shadow_ui=raw["shadow_ui"],
    )


async def element_boxes(page: Page, obs: "Observation") -> list[dict]:
    """Where each listed control sits on the screen, as fractions of it, so a report can mark it
    on the screenshot. Controls off screen are left out: they are not in the picture."""
    found = await page.evaluate("""() => [...document.querySelectorAll('[data-fl-id]')].map(e => {
        const r = e.getBoundingClientRect();
        return [Number(e.getAttribute('data-fl-id')),
                [r.left / innerWidth, r.top / innerHeight, r.width / innerWidth, r.height / innerHeight]];
    })""")
    boxes = []
    for element_id, box in found:
        element = obs.element(element_id)
        x, y, w, h = box
        if element and w > 0 and h > 0 and x >= 0 and y >= 0 and x + w <= 1.001 and y + h <= 1.001:
            boxes.append({"role": element.role, "name": element.name, "context": element.context,
                          "box": [round(v, 4) for v in box]})
    return boxes
