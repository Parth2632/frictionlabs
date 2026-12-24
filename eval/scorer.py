"""Scores a list of reported friction points against the planted-bug answer key.

Pure functions, no database and no browser: the eval stores each run's findings as JSON, and this
module re-scores them offline. Changing the matching rules therefore never needs new LLM calls.

Matching (per finding vs per planted bug), strictest first:
  YES    same category AND same page AND at least one of the bug's keywords in the finding text
         (or same category and 3+ keywords, for a finding reported on a neighbouring page)
  MAYBE  right page + wrong category with 2+ keywords, right category + wrong page with a keyword,
         or right category and page but no keyword. Only these go to the optional LLM judge, and
         every judge call is logged separately in `ambiguous`.
  NO     everything else

Metrics:
  recall    = planted bugs found / planted bugs            (planted sites only)
  precision = findings matching a planted bug / findings   (the clean control site's findings count
              as findings too: every one of them is wrong)
  fp_rate   = findings reported on the CONTROL site, per control run (ideal: 0)
  per-persona detection rate = bugs a persona's own evidence matched / planted bugs
"""

import re
from collections import defaultdict
from dataclasses import dataclass, field


@dataclass
class Issue:
    """A friction point as reported by FrictionLabs (JSON-friendly)."""

    page: str
    category: str
    element: str
    description: str
    personas: list[str] = field(default_factory=list)
    severity: int = 2


@dataclass
class Bug:
    id: str
    page: str
    category: str
    keywords: list[str]
    # If given, a finding must also say one of these: they name what is actually wrong, so that
    # noticing the right control for the wrong reason does not count.
    cause_keywords: list[str] = field(default_factory=list)


@dataclass
class SiteScore:
    site: str
    n_bugs: int
    detected: dict[str, list[str]]  # bug id -> persona names whose evidence matched
    true_positive_issues: int
    false_positive_issues: list[Issue]
    ambiguous: list[dict]  # every maybe-pair and what the judge (if any) said

    @property
    def n_issues(self) -> int:
        return self.true_positive_issues + len(self.false_positive_issues)


def _norm(page: str) -> str:
    return page[: -len("index.html")] if page.endswith("index.html") else page


def keyword_hits(issue: Issue, bug: Bug) -> int:
    text = f"{issue.element} {issue.description}".lower()
    return sum(1 for k in bug.keywords if re.search(re.escape(k.lower()), text))


def classify(issue: Issue, bug: Bug) -> str:
    cat_ok = issue.category == bug.category
    page_ok = _norm(issue.page) == _norm(bug.page)
    kw = keyword_hits(issue, bug)
    text = f"{issue.element} {issue.description}".lower()
    if bug.cause_keywords and not any(k in text for k in bug.cause_keywords):
        return "maybe" if cat_ok and page_ok else "no"
    if cat_ok and ((page_ok and kw >= 1) or kw >= 3):
        return "yes"
    if (page_ok and not cat_ok and kw >= 2) or (cat_ok and not page_ok and kw >= 1) \
            or (cat_ok and page_ok and kw == 0):
        return "maybe"
    return "no"


def _strength(issue: Issue, bug: Bug) -> tuple[int, int, int]:
    return (issue.category == bug.category, _norm(issue.page) == _norm(bug.page),
            keyword_hits(issue, bug))


def score_site(site: str, bugs: list[Bug], issues: list[Issue], judge=None) -> SiteScore:
    """`judge(issue, bug) -> bool` is optional; without it a MAYBE does not count as a match."""
    detected: dict[str, list[str]] = {}
    tp = 0
    fps: list[Issue] = []
    ambiguous: list[dict] = []

    for issue in issues:
        verdicts = [(b, classify(issue, b)) for b in bugs]
        best = None
        for b, v in sorted(verdicts, key=lambda bv: _strength(issue, bv[0]), reverse=True):
            if v == "yes":
                best = b
                break
        if best is None:
            for b, v in sorted(verdicts, key=lambda bv: _strength(issue, bv[0]), reverse=True):
                if v != "maybe":
                    continue
                answer = judge(issue, b) if judge else None
                ambiguous.append({"bug": b.id, "page": issue.page, "category": issue.category,
                                  "element": issue.element, "judge_says_match": answer})
                if answer:
                    best = b
                    break
        if best is None:
            fps.append(issue)
        else:
            tp += 1
            names = detected.setdefault(best.id, [])
            names.extend(p for p in issue.personas if p not in names)
    return SiteScore(site, len(bugs), detected, tp, fps, ambiguous)


def summarize_planted(scores: list[SiteScore], control_findings: list[int]) -> dict:
    """Aggregate over the planted sites; `control_findings` = findings count per control run."""
    n_bugs = sum(s.n_bugs for s in scores)
    found = sum(len(s.detected) for s in scores)
    issues = sum(s.n_issues for s in scores)
    tp = sum(s.true_positive_issues for s in scores)
    issues += sum(control_findings)

    per_persona: dict[str, set[str]] = defaultdict(set)
    persona_universe: set[str] = set()
    for s in scores:
        for bug_id, personas in s.detected.items():
            for p in personas:
                per_persona[p].add(bug_id)
    for s in scores:
        persona_universe.update(p for ps in s.detected.values() for p in ps)

    return {
        "bugs": n_bugs, "bugs_found": found,
        "recall": round(found / n_bugs, 3) if n_bugs else None,
        "precision": round(tp / issues, 3) if issues else None,
        "findings": issues, "true_positive_findings": tp,
        "fp_rate": round(sum(control_findings) / len(control_findings), 2) if control_findings else None,
        "per_persona_detection": {p: round(len(b) / n_bugs, 3) for p, b in sorted(per_persona.items())}
        if n_bugs else {},
        "ambiguous_pairs": sum(len(s.ambiguous) for s in scores),
    }
