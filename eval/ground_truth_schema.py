"""Schema + consistency checks for the planted-bug ground truth.

The scorer (Phase 5) trusts these files completely, so we check them hard: every bug in the
JSON must exist exactly once in the site's HTML as a data-bug-id attribute, and vice versa.
Otherwise recall/precision would be silently computed against the wrong answer key.
"""

import json
import re
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, Field, model_validator


class Category(StrEnum):
    """The friction taxonomy. The agent's reports use the same categories (Phase 4), which is
    what lets the scorer match on category instead of fuzzy text."""

    unlabelled_control = "unlabelled_control"  # button/switch with no accessible name
    misleading_label = "misleading_label"  # text says one thing, behaviour/state says another
    hidden_required_field = "hidden_required_field"  # required input the user can't see/find
    vague_error = "vague_error"  # error that doesn't say what's wrong or where
    data_loss = "data_loss"  # user's input silently discarded
    broken_navigation = "broken_navigation"  # back/history doesn't behave as expected
    dead_end = "dead_end"  # page with no way forward or out
    # --- v2: bugs that only a screenshot (or a mobile viewport) reveals ---
    low_contrast = "low_contrast"  # text too faint to read
    obscured_element = "obscured_element"  # something sits on top of a control
    fake_affordance = "fake_affordance"  # clickable thing that does not look clickable
    layout_overflow = "layout_overflow"  # content cut off / needs sideways scrolling
    small_target = "small_target"  # tap target too small to hit on a phone
    # --- v3: bugs the browser's developer tools show ---
    late_charge = "late_charge"  # a mandatory charge first shown late
    failed_request = "failed_request"  # the server refuses or fails and the page hides it
    code_error = "code_error"  # the page's own script breaks


V1_CATEGORIES = tuple(Category)[:7]


class PlantedBug(BaseModel):
    id: str
    page: str  # URL path where the bug is observable, e.g. "/signup/profile.html"
    element: str  # plain-English description, as a human tester would phrase it
    element_keywords: list[str] = Field(min_length=1)  # lowercase words used by the rule matcher
    category: Category
    cause_keywords: list[str] = []  # a finding must mention one of these (see scorer.Bug)
    severity: int = Field(ge=1, le=4)  # 1 cosmetic .. 4 blocks the task
    description: str  # what is wrong
    trigger: str  # what an agent must do to run into it


class Success(BaseModel):
    """How the scorer decides a persona completed the goal."""

    url_contains: str | None = None
    text_contains: str | None = None

    @model_validator(mode="after")
    def _one_required(self):
        if not (self.url_contains or self.text_contains):
            raise ValueError("success needs url_contains or text_contains")
        return self


class SiteGroundTruth(BaseModel):
    site: str
    version: int = 1  # 1 = text-only benchmark, 2 = vision / mobile benchmark
    device: str = "desktop"  # "mobile" sites are tested with a phone-sized browser
    start_path: str
    goal: str
    audience: str
    success: Success
    bugs: list[PlantedBug]

    @model_validator(mode="after")
    def _ids_valid(self):
        ids = [b.id for b in self.bugs]
        if len(ids) != len(set(ids)):
            raise ValueError(f"{self.site}: duplicate bug ids")
        for b in self.bugs:
            if not b.id.startswith(f"{self.site}-"):
                raise ValueError(f"{b.id}: id must start with '{self.site}-'")
        return self


BUG_ID_ATTR = re.compile(r'data-bug-id="([^"]+)"')


def load_ground_truth(gt_dir: Path) -> dict[str, SiteGroundTruth]:
    return {
        p.stem: SiteGroundTruth.model_validate(json.loads(p.read_text(encoding="utf-8")))
        for p in sorted(gt_dir.glob("*.json"))
    }


def bug_ids_in_html(site_dir: Path) -> dict[str, list[str]]:
    """Map bug id -> list of files containing it as an attribute (comments don't count)."""
    found: dict[str, list[str]] = {}
    for html in site_dir.rglob("*.html"):
        text = html.read_text(encoding="utf-8")
        text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)  # ignore commented-out markup
        for bug_id in BUG_ID_ATTR.findall(text):
            found.setdefault(bug_id, []).append(html.relative_to(site_dir).as_posix())
    return found


def check_consistency(gt_dir: Path, sites_dir: Path) -> list[str]:
    """Return a list of human-readable problems; empty means everything lines up."""
    problems: list[str] = []
    truth = load_ground_truth(gt_dir)

    for site, gt in truth.items():
        site_dir = sites_dir / site
        if not site_dir.is_dir():
            problems.append(f"{site}: no folder {site_dir}")
            continue
        in_html = bug_ids_in_html(site_dir)
        declared = {b.id for b in gt.bugs}

        for bug_id in sorted(declared - set(in_html)):
            problems.append(f"{bug_id}: in ground truth but no data-bug-id in HTML")
        for bug_id in sorted(set(in_html) - declared):
            problems.append(f"{bug_id}: data-bug-id in HTML but not in ground truth")
        for bug_id, files in in_html.items():
            if len(files) > 1:
                problems.append(f"{bug_id}: appears {len(files)} times in HTML {files}")

        for bug in gt.bugs:
            page_file = sites_dir / bug.page.strip("/")
            if bug.page.endswith("/"):
                page_file = page_file / "index.html"
            if not page_file.is_file():
                problems.append(f"{bug.id}: page {bug.page} does not exist")
            elif bug.id in in_html:
                expected = page_file.relative_to(site_dir).as_posix()
                if expected not in in_html[bug.id]:
                    problems.append(
                        f"{bug.id}: ground truth says {bug.page}, attribute is elsewhere"
                    )

    # No planted-bug attributes may exist in a folder with no ground-truth entry (e.g. a typo'd
    # site name), and the control must be genuinely clean.
    for folder in sites_dir.iterdir():
        if folder.is_dir() and folder.name not in truth and folder.name not in ("assets", "factory"):
            problems.append(f"{folder.name}: site folder has no ground-truth file")
    control = truth.get("control")
    if control is None:
        problems.append("control: missing control.json")
    elif control.bugs:
        problems.append("control: must have zero planted bugs")

    return problems
