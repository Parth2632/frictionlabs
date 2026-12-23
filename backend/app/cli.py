"""Command line entry point.

    python -m app.cli run --site signup                       # one preset persona
    python -m app.cli run --site checkout --personas all      # all four presets + report
    python -m app.cli run --site signup --personas generate --audience "college students"
    python -m app.cli run --url http://localhost:8080/control/ --goal "Subscribe"
    python -m app.cli report --test-run 12 [--json]

`--site` is a shortcut for the benchmark sites: it reads the URL, goal and audience from
eval/ground_truth/<site>.json and checks the success condition at the end. That check is a
quick sanity test only; the real scorer is eval/scorer.py.
"""

import argparse
import asyncio
import json
import logging
import sys
from pathlib import Path

from playwright.async_api import Error as BrowserError

from app.agent.browser import RobotsDisallowed
from app.agent.graph import StepRecord
from app.agent.runner import (
    RunResult,
    get_or_create_preset,
    get_or_create_project,
    run_test,
    save_generated,
)
from app.analysis.report import build_report, render_markdown
from app.core.config import get_settings
from app.db.session import _session_factory
from app.llm.client import LLMClient, LLMError
from app.personas.generator import generate_personas
from app.personas.presets import PRESETS

REPO_ROOT = Path(__file__).resolve().parents[2]
BENCHMARK_BASE = "http://localhost:8080"
EXIT_THRESHOLD = 3  # distinct from 1 (model unavailable) and 2 (bad arguments), for CI


def _print_step(rec: StepRecord) -> None:
    flag = f"  confusion={rec.confusion}" if rec.confusion else ""
    detail = {k: v for k, v in rec.action.items() if k != "type"}
    print(f"  [{rec.idx + 1:>2}] {rec.url}\n       {rec.action['type']} {detail or ''}{flag}"
          f"  ->  {rec.outcome}")


def _success_met(success: dict, result: RunResult) -> bool:
    if success.get("url_contains") and success["url_contains"] in result.final_url:
        return True
    return bool(success.get("text_contains") and success["text_contains"] in result.final_text)


async def _run(args: argparse.Namespace) -> int:
    success = audience = None
    if args.site:
        gt_path = REPO_ROOT / "eval" / "ground_truth" / f"{args.site}.json"
        if not gt_path.exists():
            print(f"No ground truth for site '{args.site}' at {gt_path}", file=sys.stderr)
            return 2
        gt = json.loads(gt_path.read_text(encoding="utf-8"))
        url = args.url or args.base + gt["start_path"]
        goal, success, audience = args.goal or gt["goal"], gt["success"], gt["audience"]
    elif args.url and args.goal:
        url, goal = args.url, args.goal
    else:
        print("Give --site, or both --url and --goal.", file=sys.stderr)
        return 2
    audience = args.audience or audience or "general web users"

    settings = get_settings()
    llm = LLMClient(settings)
    try:
        with _session_factory()() as db:
            project = get_or_create_project(db, url, goal, audience=audience)
            if args.personas == "generate":
                specs = await generate_personas(llm, audience, args.count)
                personas = save_generated(db, project, specs)
            else:
                desktop = [k for k, p in PRESETS.items() if p.traits.device == "desktop"]
                keys = desktop if args.personas == "all" else args.personas.split(",")
                personas = [get_or_create_preset(db, PRESETS[k]) for k in keys]
            db.commit()
            print(f"Site: {url}\nGoal: {goal}\nPersonas: {', '.join(p.name for p in personas)}\n")

            def done(r: RunResult) -> None:
                ok = "" if success is None else f"  goal reached: {_success_met(success, r)}"
                print(f"  => {r.persona_name}: {r.outcome.value} in {r.steps} steps, "
                      f"{r.tokens} tokens{ok}\n")

            def started(rec: StepRecord) -> None:
                _print_step(rec)

            test_run, _results = await run_test(
                db, llm, settings, project, personas, url=url, goal=goal, strategy=args.strategy,
                headless=not args.headed, max_steps=args.max_steps, on_step=started,
                on_persona_done=done, use_analyst=not args.no_analyst, vision=args.vision,
            )
            report = build_report(db, test_run.id)
            markdown = render_markdown(report)
            print(markdown)
            print(f"(test_run id: {test_run.id})")
            if args.output:
                Path(args.output).write_text(markdown, encoding="utf-8")
            if args.json_output:
                Path(args.json_output).write_text(json.dumps(report, indent=2), encoding="utf-8")
            worst = max((f["severity"] for f in report["friction"]), default=0)
            if args.fail_on and worst >= args.fail_on:
                print(f"\nFAIL: found a severity-{worst} friction point (threshold {args.fail_on}).",
                      file=sys.stderr)
                return EXIT_THRESHOLD
    except LLMError as e:
        print(f"\nRun failed: the language model was unavailable.\n  {e}", file=sys.stderr)
        return 1
    except (RobotsDisallowed, BrowserError) as e:
        print(f"\nRun failed: the site could not be opened.\n  {str(e).splitlines()[0]}", file=sys.stderr)
        return 1
    finally:
        await llm.aclose()
    return 0


def _report(args: argparse.Namespace) -> int:
    with _session_factory()() as db:
        report = build_report(db, args.test_run)
    print(json.dumps(report, indent=2) if args.json else render_markdown(report))
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(prog="frictionlabs")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="run personas on one site and print the friction report")
    run.add_argument("--site", help="benchmark site: signup, checkout, settings, control")
    run.add_argument("--base", default=BENCHMARK_BASE, help="where the benchmark sites are served")
    run.add_argument("--url")
    run.add_argument("--goal")
    run.add_argument("--audience", help="target-user description (used by --personas generate)")
    run.add_argument("--personas", default="first_year_student",
                     help="'all' (the desktop presets), 'generate', or comma-separated preset "
                     "keys: " + ", ".join(PRESETS))
    run.add_argument("--count", type=int, default=4, help="how many personas to generate (3-5)")
    run.add_argument("--strategy", default="persona_rules", choices=["persona_rules", "baseline"])
    run.add_argument("--max-steps", type=int, help="override MAX_STEPS_PER_PERSONA")
    run.add_argument("--vision", action="store_true",
                     help="send screenshots to the vision model (finds visual-only problems)")
    run.add_argument("--no-analyst", action="store_true", help="skip the LLM misleading-label pass")
    run.add_argument("--output", help="also write the markdown report to this file")
    run.add_argument("--json-output", help="also write the full report as JSON to this file")
    run.add_argument("--fail-on", type=int, choices=[1, 2, 3, 4], default=0,
                     help="exit with code 3 if any friction point has at least this severity (CI)")
    run.add_argument("--headed", action="store_true", help="show the browser window")

    rep = sub.add_parser("report", help="print the report of a finished test run")
    rep.add_argument("--test-run", type=int, required=True)
    rep.add_argument("--json", action="store_true")

    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING)
    if args.command == "report":
        sys.exit(_report(args))
    sys.exit(asyncio.run(_run(args)))


if __name__ == "__main__":
    main()
