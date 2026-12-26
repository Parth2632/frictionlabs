"""FrictionLabs evaluation harness. Run from the repo root with `make eval`.

Suites
  planted          4 benchmark sites with answer keys (3 with planted bugs, 1 clean control)
  real             public sites with a code-checked success condition (task completion rate)
  personalization  same site, two different audiences: do the personas and findings differ?

Every (suite, site, model, strategy, personas) run is cached as JSON in eval/cache, so a re-run
only does what is missing. That matters: the free Groq tier allows ~100 requests/day PER MODEL,
so a full sweep takes several days or the local Ollama model. When the quota runs out the
harness stops cleanly and reports what it has; run it again later to continue.

    python eval/run_eval.py --suite planted --models groq:openai/gpt-oss-120b --strategies persona_rules
    python eval/run_eval.py --report-only        # re-score cached runs, rewrite results.md/json
"""

import argparse
import asyncio
import functools
import json
import os
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "eval"))

from scorer import Bug, Issue, score_site, summarize_planted  # noqa: E402
from sqlalchemy import delete  # noqa: E402

from app.agent.runner import (  # noqa: E402
    get_or_create_preset,
    get_or_create_project,
    run_test,
    save_generated,
)
from app.analysis.report import build_report  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.db.session import _session_factory  # noqa: E402
from app.llm.client import LLMClient, LLMError  # noqa: E402
from app.models import EvalResult, EvalSuite  # noqa: E402
from app.personas.generator import generate_personas  # noqa: E402
from app.personas.presets import PRESETS  # noqa: E402

EVAL = ROOT / "eval"
CACHE = EVAL / "cache"
PLANTED_SITES = ["signup", "checkout", "settings", "control"]  # v1: text-only
V2_SITES = ["visual", "mobile"]  # v2: need screenshots / a phone viewport
# Written without sight of the detectors and never to be tuned on: the honest number.
HOLDOUT_SITES = ["holdout_library", "holdout_clinic"]
# Real network and script failures, each with a fixed twin. Scored apart from the 18 bugs.
DEVTOOLS_SITES = ["net_events", "net_events_clean", "net_repairs", "net_repairs_clean"]
SHOP_SITES = ["shop_late_a", "shop_late_b", "shop_honest_a", "shop_honest_b"]
MOBILE_PERSONA = "mobile_commuter"
BENCH_BASE = os.getenv("BENCH_BASE", "http://localhost:8080")
# Two audiences that should lead to visibly different personas and findings.
AUDIENCES = {
    "novice": "Older adults shopping online for the first time; low tech skill, easily confused, "
              "some read English as a second language.",
    "expert": "Busy, tech-savvy professionals who shop online daily and have no patience for "
              "friction; some use screen readers.",
}


class QuotaExhausted(Exception):
    pass


def truth_path(site: str) -> Path:
    """Hand-written answer keys, or the ones the bug factory generated."""
    path = EVAL / "ground_truth" / f"{site}.json"
    return path if path.exists() else EVAL / "factory" / f"{site}.json"


def factory_sites() -> list[str]:
    """Every proven broken copy, then the untouched sites they were made from."""
    keys = json.loads((EVAL / "factory" / "keys.json").read_text(encoding="utf-8"))
    return [k["id"] for k in keys] + sorted({k["page"].split("/")[1] for k in keys})


def success_met(success: dict, final_url: str, final_text: str) -> bool:
    if success.get("url_contains") and success["url_contains"] in final_url:
        return True
    return bool(success.get("text_contains") and success["text_contains"] in final_text)


def make_settings(model_spec: str, max_steps: int):
    """'groq:openai/gpt-oss-120b' or 'ollama:llama3:latest' -> Settings for that model."""
    provider, model = model_spec.split(":", 1)
    update = {"llm_provider": provider, "max_steps_per_persona": max_steps,
              "llm_fallback_enabled": False,  # eval numbers must be for ONE model
              "llm_max_retry_after_seconds": 75.0, "llm_rate_limit_retries": 4}
    update[f"{provider}_model"] = model
    return get_settings().model_copy(update=update)


def cache_path(suite: str, site: str, model_spec: str, strategy: str, tag: str) -> Path:
    name = f"{suite}__{site}__{model_spec}__{strategy}__{tag}".replace("/", "_").replace(":", "-")
    return CACHE / f"{name}.json"


async def run_one(suite, site_id, url, goal, success, audience, model_spec, strategy, persona_keys,
                  max_steps, generate=False, vision=False) -> dict:
    """One test run (all personas on one site) -> a JSON-able record."""
    settings = make_settings(model_spec, max_steps)
    llm = LLMClient(settings)
    started = time.monotonic()
    try:
        with _session_factory()() as db:
            project = get_or_create_project(db, url, goal, audience=audience)
            if generate:
                personas = save_generated(db, project, await generate_personas(llm, audience, 3))
            else:
                personas = [get_or_create_preset(db, PRESETS[k]) for k in persona_keys]
            db.commit()
            test_run, results = await run_test(db, llm, settings, project, personas, url=url,
                                               goal=goal, strategy=strategy, max_steps=max_steps,
                                               vision=vision)
            report = build_report(db, test_run.id)
    except LLMError as e:
        raise QuotaExhausted(str(e)) from e
    finally:
        await llm.aclose()

    people = []
    for r in results:
        people.append({
            "name": r.persona_name, "outcome": r.outcome.value, "steps": r.steps, "tokens": r.tokens,
            "goal_reached": success_met(success, r.final_url, r.final_text) if success else None,
        })
    return {
        "suite": suite, "site": site_id, "model": model_spec, "strategy": strategy,
        "vision": vision, "test_run_id": test_run.id, "seconds": round(time.monotonic() - started),
        "personas": people, "tokens": sum(p["tokens"] for p in people),
        "traits": [p["traits"] for p in report["personas"]],
        "issues": [{
            "page": f["page"], "category": f["category"], "element": f["element"],
            "description": f["description"], "personas": f["personas"], "severity": f["severity"],
        } for f in report["friction"]],
    }


def cached_or_run(path: Path, args, **kw) -> dict | None:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    if args.dry_run:
        return None
    try:
        record = asyncio.run(run_one(**kw))
    except QuotaExhausted as e:
        print(f"  stopped: the model is unavailable ({str(e)[:140]}). Re-run later to resume.")
        raise
    except Exception as e:  # noqa: BLE001 - one broken site must not abort the whole sweep
        print(f"  site failed: {type(e).__name__}: {str(e)[:140]}")
        record = {"suite": kw["suite"], "site": kw["site_id"], "model": kw["model_spec"],
                  "strategy": kw["strategy"], "error": f"{type(e).__name__}: {str(e)[:200]}",
                  "personas": [], "issues": [], "tokens": 0}
    CACHE.mkdir(exist_ok=True)
    path.write_text(json.dumps(record, indent=2), encoding="utf-8")
    return record


# ---------------- suites ----------------


def run_planted(args, model_spec, strategy, suite="planted", sites=PLANTED_SITES):
    keys = args.personas.split(",")
    for site in sites:
        gt = json.loads(truth_path(site).read_text(encoding="utf-8"))
        tag = f"{len(keys)}p{args.max_steps}s-{'+'.join(keys)}"
        path = cache_path(suite, site, model_spec, strategy, tag)
        print(f"[{suite}] {site} | {model_spec} | {strategy}" + ("  (cached)" if path.exists() else ""))
        cached_or_run(path, args, suite=suite, site_id=site, url=BENCH_BASE + gt["start_path"],
                      goal=gt["goal"], success=gt["success"], audience=gt["audience"],
                      model_spec=model_spec, strategy=strategy, persona_keys=keys,
                      max_steps=args.max_steps)


def run_v2(args, model_spec, strategy):
    """The same site with and without the v2 capability, so the table shows what it adds."""
    keys = args.personas.split(",")
    variants = {
        "visual": [("vision", True, keys), ("text-only", False, keys)],
        "mobile": [("desktop-persona", False, ["first_year_student"]),
                   ("phone-persona", False, [MOBILE_PERSONA]),
                   ("phone-persona+vision", True, [MOBILE_PERSONA])],
    }
    for site in args.v2_sites.split(","):
        gt = json.loads(truth_path(site).read_text(encoding="utf-8"))
        for variant, vision, persona_keys in variants[site]:
            if (vision and model_spec.startswith("ollama:")
                    and model_spec != f"ollama:{get_settings().ollama_vision_model}"):
                print(f"[v2] {site} / {variant} | skipped: this local model cannot see images")
                continue
            path = cache_path("v2", f"{site}-{variant}", model_spec, strategy,
                              f"{len(persona_keys)}p{args.max_steps}s-{'+'.join(persona_keys)}")
            print(f"[v2] {site} / {variant} | {model_spec}" + ("  (cached)" if path.exists() else ""))
            cached_or_run(path, args, suite="v2", site_id=f"{site}-{variant}",
                          url=BENCH_BASE + gt["start_path"], goal=gt["goal"],
                          success=gt["success"], audience=gt["audience"], model_spec=model_spec,
                          strategy=strategy, persona_keys=persona_keys, max_steps=args.max_steps,
                          vision=vision)


def run_real(args, model_spec, strategy):
    sites = json.loads((EVAL / "real_sites.json").read_text(encoding="utf-8"))["sites"]
    for s in sites[: args.real_limit]:
        path = cache_path("real", s["id"], model_spec, strategy, f"1p{args.max_steps}s")
        print(f"[real] {s['id']} | {model_spec} | {strategy}" + ("  (cached)" if path.exists() else ""))
        cached_or_run(path, args, suite="real", site_id=s["id"], url=s["url"], goal=s["goal"],
                      success=s["success"], audience="general web users", model_spec=model_spec,
                      strategy=strategy, persona_keys=["first_year_student"],
                      max_steps=args.max_steps)


def run_personalization(args, model_spec, strategy):
    gt = json.loads((EVAL / "ground_truth" / "checkout.json").read_text(encoding="utf-8"))
    for name, audience in AUDIENCES.items():
        path = cache_path("personalization", f"checkout-{name}", model_spec, strategy,
                          f"3p{args.max_steps}s")
        print(f"[personalization] audience={name} | {model_spec}"
              + ("  (cached)" if path.exists() else ""))
        cached_or_run(path, args, suite="personalization", site_id=f"checkout-{name}",
                      url=BENCH_BASE + gt["start_path"], goal=gt["goal"], success=gt["success"],
                      audience=audience, model_spec=model_spec, strategy=strategy,
                      persona_keys=[], max_steps=args.max_steps, generate=True)


# ---------------- scoring + reporting ----------------


def load_records() -> list[dict]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(CACHE.glob("*.json"))
            if p.name != "judge.json"]


def to_issues(record) -> list[Issue]:
    return [Issue(**i) for i in record["issues"]]


def _pset(rec) -> str:
    """Which persona panel produced a cell, e.g. 'Dev + Priya'."""
    return " + ".join(sorted(p["name"].split(" (")[0] for p in rec["personas"]))


def _merge(recs: list[dict]) -> dict:
    """Combine cells of the same site run by different persona panels into one bigger panel."""
    return {**recs[0], "personas": [p for r in recs for p in r["personas"]],
            "issues": [i for r in recs for i in r["issues"]]}


def _planted_row(model, strategy, panel, sites) -> dict | None:
    scores, control, ppl = [], [], []
    for site, rec in sites.items():
        gt = json.loads(truth_path(site).read_text(encoding="utf-8"))
        ppl += rec["personas"]
        if not gt["bugs"]:
            control.append(len(rec["issues"]))
            continue
        bugs = [Bug(b["id"], b["page"], b["category"], b["element_keywords"], b.get("cause_keywords", []))
                for b in gt["bugs"]]
        scores.append(score_site(site, bugs, to_issues(rec)))
    if not scores:
        return None
    summ = summarize_planted(scores, control)
    n = len(ppl) or 1
    return {
        "model": model, "strategy": strategy, "panel": panel, "sites_run": sorted(sites), **summ,
        "completion_rate": round(sum(bool(p["goal_reached"]) for p in ppl) / n, 3),
        "avg_steps": round(sum(p["steps"] for p in ppl) / n, 1),
        "avg_tokens_per_persona": round(sum(p["tokens"] for p in ppl) / n),
        "ambiguous": [a for s in scores for a in s.ambiguous],
        "missed": {s.site: sorted({b["id"] for b in json.loads(
            truth_path(s.site).read_text(encoding="utf-8"))["bugs"]}
            - set(s.detected)) for s in scores},
    }


def planted_rows(records, suite="planted") -> list[dict]:
    by_panel = defaultdict(lambda: defaultdict(dict))  # (model, strategy) -> panel -> site -> cell
    for r in records:
        if r["suite"] == suite and not r.get("error"):
            by_panel[(r["model"], r["strategy"])][_pset(r)][r["site"]] = r
    rows = []
    for (model, strategy), panels in sorted(by_panel.items()):
        for panel, sites in sorted(panels.items()):
            if row := _planted_row(model, strategy, panel, sites):
                rows.append(row)
        if len(panels) > 1:  # the same sites tested by several panels: also report them together
            common = set.intersection(*(set(p) for p in panels.values()))
            merged = {site: _merge([p[site] for p in panels.values()]) for site in common}
            if row := _planted_row(model, strategy, "all panels together", merged):
                rows.append(row)
    return rows


def real_rows(records) -> list[dict]:
    by_cfg = defaultdict(list)
    for r in records:
        if r["suite"] == "real":
            by_cfg[(r["model"], r["strategy"])].append(r)
    rows = []
    for (model, strategy), recs in sorted(by_cfg.items()):
        ok = [r for r in recs if not r.get("error")]
        ppl = [p for r in ok for p in r["personas"]]
        rows.append({
            "model": model, "strategy": strategy, "sites": len(recs), "site_errors": len(recs) - len(ok),
            "completed": sum(bool(p["goal_reached"]) for p in ppl),
            "completion_rate": (round(sum(bool(p["goal_reached"]) for p in ppl) / len(ppl), 3)
                                if ppl else None),
            "avg_steps": round(sum(p["steps"] for p in ppl) / len(ppl), 1) if ppl else None,
            "avg_tokens": round(sum(p["tokens"] for p in ppl) / len(ppl)) if ppl else None,
            "per_site": {r["site"]: (r.get("error") or ("ok" if r["personas"][0]["goal_reached"] else
                                                       r["personas"][0]["outcome"])) for r in recs},
        })
    return rows


def v2_rows(records) -> list[dict]:
    rows = []
    for r in sorted((r for r in records if r["suite"] == "v2" and not r.get("error")),
                    key=lambda r: (r["site"], r["model"])):
        site, variant = r["site"].split("-", 1)
        gt = json.loads(truth_path(site).read_text(encoding="utf-8"))
        bugs = [Bug(b["id"], b["page"], b["category"], b["element_keywords"]) for b in gt["bugs"]]
        score = score_site(site, bugs, to_issues(r))
        ppl = r["personas"]
        rows.append({
            "site": site, "variant": variant, "model": r["model"], "bugs": len(bugs),
            "found": sorted(score.detected), "missed": sorted({b.id for b in bugs} - set(score.detected)),
            "recall": round(len(score.detected) / len(bugs), 3),
            "findings": score.n_issues, "false_positives": len(score.false_positive_issues),
            "personas": len(ppl),
            "goal_reached": f"{sum(bool(p['goal_reached']) for p in ppl)}/{len(ppl)}",
            "tokens_per_persona": round(sum(p["tokens"] for p in ppl) / len(ppl)) if ppl else 0,
        })
    return rows


def personalization_rows(records) -> list[dict]:
    by_cfg = defaultdict(dict)
    for r in records:
        if r["suite"] == "personalization" and not r.get("error"):
            by_cfg[(r["model"], r["strategy"])][r["site"].split("-")[-1]] = r
    rows = []
    for (model, strategy), pair in sorted(by_cfg.items()):
        if len(pair) < 2:
            continue
        a, b = pair["novice"], pair["expert"]

        def mean(rec, key):
            return round(sum(t[key] for t in rec["traits"]) / len(rec["traits"]), 2)

        fa = {(i["page"], i["category"]) for i in a["issues"]}
        fb = {(i["page"], i["category"]) for i in b["issues"]}
        union = fa | fb
        rows.append({
            "model": model, "strategy": strategy,
            "avg_patience": {"novice": mean(a, "patience"), "expert": mean(b, "patience")},
            "persona_names": {"novice": [p["name"] for p in a["personas"]],
                              "expert": [p["name"] for p in b["personas"]]},
            "completion": {"novice": sum(bool(p["goal_reached"]) for p in a["personas"]),
                           "expert": sum(bool(p["goal_reached"]) for p in b["personas"])},
            "findings": {"novice": len(fa), "expert": len(fb)},
            "finding_overlap_jaccard": round(len(fa & fb) / len(union), 2) if union else None,
            "only_novice": sorted(f"{c} {p}" for p, c in fa - fb),
            "only_expert": sorted(f"{c} {p}" for p, c in fb - fa),
        })
    return rows


def holdout_table(rows) -> list[str]:
    md = ["", "## 5. Unseen sites (holdout)", "",
          "Two sites with planted bugs, written by an author who had not seen the detectors. One later fix "
          "(filler words read as a missing field) came from looking at them.", "",
          "| Model | Personas | Bugs found | Recall | Precision | Goal reached | Avg steps |",
          "|---|---|---|---|---|---|---|"]
    pct = lambda x: "n/a" if x is None else f"{x:.0%}"  # noqa: E731
    md += [f"| {r['model']} | {r['panel']} | {r['bugs_found']}/{r['bugs']} | {pct(r['recall'])} | "
           f"{pct(r['precision'])} | {pct(r['completion_rate'])} | {r['avg_steps']} |" for r in rows]
    return md if rows else md[:-2] + ["_not run yet_"]


def write_outputs(records):
    holdout = planted_rows(records, "holdout")
    planted, real, pers = planted_rows(records), real_rows(records), personalization_rows(records)
    v2 = v2_rows(records)
    (EVAL / "results.json").write_text(json.dumps(
        {"planted": planted, "real": real, "personalization": pers, "v2": v2, "holdout": holdout},
        indent=2),
        encoding="utf-8")

    pct = lambda x: "n/a" if x is None else f"{x:.0%}"  # noqa: E731
    md = ["# FrictionLabs evaluation results", "",
          "Generated by `make eval` from cached runs in `eval/cache/`. Free-tier cost: $0.", ""]
    md += ["## 1. Planted-bug benchmark", "",
           "Recall = planted bugs found / planted bugs. Precision = findings that match a planted "
           "bug / all findings. FP rate = findings reported on the clean control site, per run "
           "(ideal 0).", "",
           "| Model | Strategy | Personas | Sites | Bugs found | Recall | Precision | Control FP/run | "
           "Goal reached | Avg steps | Tokens/persona |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in planted:
        md.append(f"| {r['model']} | {r['strategy']} | {r['panel']} | {len(r['sites_run'])}/4 | "
                  f"{r['bugs_found']}/{r['bugs']} | {pct(r['recall'])} | {pct(r['precision'])} | "
                  f"{r['fp_rate']} | {pct(r['completion_rate'])} | {r['avg_steps']} | "
                  f"{r['avg_tokens_per_persona']} |")
    if not planted:
        md.append("| _no planted runs yet_ | | | | | | | | | | |")
    for r in planted:
        md += ["", f"**{r['model']} / {r['strategy']} / {r['panel']}** missed bugs: "
               + (", ".join(f"{s}: {', '.join(m) or 'none'}" for s, m in r["missed"].items()))
               + f". Ambiguous matches (logged, not counted without a judge): {r['ambiguous_pairs']}.",
               f"Per-persona detection rate: {r['per_persona_detection']}"]
    md += ["", "## 2. Real public sites (task completion)", "",
           "One persona per site, success checked by code against the final URL/page text.", "",
           "| Model | Strategy | Sites run | Completed | Completion | Avg steps | Tokens/run | Site errors |",
           "|---|---|---|---|---|---|---|---|"]
    for r in real:
        md.append(f"| {r['model']} | {r['strategy']} | {r['sites']} | {r['completed']} | "
                  f"{pct(r['completion_rate'])} | {r['avg_steps']} | {r['avg_tokens']} | "
                  f"{r['site_errors']} |")
    if not real:
        md.append("| _no real-site runs yet_ | | | | | | | |")
    for r in real:
        md += ["", f"{r['model']} / {r['strategy']}: " + ", ".join(
            f"{k}={v}" for k, v in r["per_site"].items())]
    md += ["", "## 3. Personalization check", "",
           "Same site, two target audiences. The personas generated for each audience should differ, "
           "and so should what they struggle with.", ""]
    for r in pers:
        md += [f"**{r['model']} / {r['strategy']}**", "",
               f"- Novice-audience personas: {', '.join(r['persona_names']['novice'])} "
               f"(avg patience {r['avg_patience']['novice']})",
               f"- Expert-audience personas: {', '.join(r['persona_names']['expert'])} "
               f"(avg patience {r['avg_patience']['expert']})",
               f"- Findings: {r['findings']['novice']} vs {r['findings']['expert']}; overlap "
               f"(Jaccard) {r['finding_overlap_jaccard']}",
               f"- Only for novices: {r['only_novice'] or 'none'}",
               f"- Only for experts: {r['only_expert'] or 'none'}", ""]
    if not pers:
        md.append("_no personalization runs yet_")
    md += ["", "## 4. v1 vs v2: what vision and phone viewports add", "",
           "Same site, same model; only the capability changes. Visual and phone-only bugs are "
           "invisible to a text-only desktop reader by construction.", "",
           "| Site | Variant | Model | Personas | Bugs found | Recall | Findings | False positives | "
           "Goal reached | Tokens/persona |", "|---|---|---|---|---|---|---|---|---|---|"]
    for r in v2:
        md.append(f"| {r['site']} | {r['variant']} | {r['model']} | {r['personas']} | "
                  f"{len(r['found'])}/{r['bugs']} | "
                  f"{pct(r['recall'])} | {r['findings']} | {r['false_positives']} | "
                  f"{r['goal_reached']} | {r['tokens_per_persona']} |")
    if not v2:
        md.append("| _no v2 runs yet_ | | | | | | | | | |")
    md += holdout_table(holdout)
    (EVAL / "results.md").write_text("\n".join(md) + "\n", encoding="utf-8")

    # Mirror the headline numbers into the eval_results table for the dashboard / API.
    with _session_factory()() as db:
        db.execute(delete(EvalResult))  # the table mirrors the current results.json, not a history
        for r in planted:
            db.add(EvalResult(suite=EvalSuite.planted, model=r["model"], prompt_strategy=r["strategy"],
                              recall=r["recall"], precision=r["precision"], fp_rate=r["fp_rate"],
                              completion_rate=r["completion_rate"], avg_cost=0.0,
                              avg_steps=r["avg_steps"]))
        for r in real:
            db.add(EvalResult(suite=EvalSuite.real, model=r["model"], prompt_strategy=r["strategy"],
                              completion_rate=r["completion_rate"], avg_cost=0.0,
                              avg_steps=r["avg_steps"]))
        db.commit()
    print(f"wrote {EVAL / 'results.md'} and results.json")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--suite", default="planted",
                    help="planted | v2 | real | personalization | all")
    ap.add_argument("--models", default="groq:openai/gpt-oss-120b",
                    help="comma list of provider:model, e.g. groq:openai/gpt-oss-20b,ollama:llama3:latest")
    ap.add_argument("--strategies", default="persona_rules", help="persona_rules,baseline")
    ap.add_argument("--personas", default="first_year_student,screen_reader_user")
    ap.add_argument("--max-steps", type=int, default=12)
    ap.add_argument("--v2-sites", default=",".join(V2_SITES), help="which v2 sites to run")
    ap.add_argument("--real-limit", type=int, default=16, help="how many real sites to run")
    ap.add_argument("--dry-run", action="store_true", help="only list what would run / re-score")
    ap.add_argument("--report-only", action="store_true")
    args = ap.parse_args()
    if args.report_only:
        args.dry_run = True

    every = ["planted", "v2", "real", "personalization", "holdout", "devtools", "shops"]
    # "factory" is not part of "all": its sites exist only after eval/bug_factory.py has run.
    suites = every if args.suite == "all" else [args.suite]
    try:
        for model in args.models.split(","):
            for strategy in args.strategies.split(","):
                for suite in suites:
                    holdout = functools.partial(run_planted, suite="holdout", sites=HOLDOUT_SITES)
                    devtools = functools.partial(run_planted, suite="devtools", sites=DEVTOOLS_SITES)
                    shops = functools.partial(run_planted, suite="shops", sites=SHOP_SITES)
                    def factory(a, m, s):
                        run_planted(a, m, s, suite="factory", sites=factory_sites())

                    {"planted": run_planted, "v2": run_v2, "real": run_real, "holdout": holdout,
                     "devtools": devtools, "shops": shops, "factory": factory,
                     "personalization": run_personalization}[suite](args, model, strategy)
    except QuotaExhausted:
        pass
    write_outputs(load_records())


if __name__ == "__main__":
    main()
