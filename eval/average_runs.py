"""Average and range of several eval runs of the same code.

The model is not deterministic, so one run cannot show whether a change helped. Each run's cache
files are kept in eval/runs/<label>/run<N>/ and scored here with the normal scorer.

    python eval/average_runs.py baseline
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "eval"))

from run_eval import _planted_row  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app.analysis.aggregator import norm_page  # noqa: E402
from app.db.session import _session_factory  # noqa: E402
from app.models import PersonaRun, Step  # noqa: E402

# The two sets are reported apart so that the original 18-bug score stays comparable over time.
SETS = {
    "18 original bugs": ["signup", "checkout", "settings", "control"],
    "8 development bugs": ["holdout_library", "holdout_clinic"],
}
MEASURES = ["bugs_found", "recall", "precision", "fp_rate", "completion_rate",
            "pages_per_tester", "seconds_per_step"]


def pages_per_tester(records: list[dict]) -> float:
    """How many different pages each tester saw, read from the saved steps."""
    counts = []
    with _session_factory()() as db:
        for record in records:
            query = select(PersonaRun).where(PersonaRun.test_run_id == record["test_run_id"])
            for run in db.scalars(query):
                urls = db.scalars(select(Step.url).where(Step.persona_run_id == run.id))
                counts.append(len({norm_page(u) for u in urls}))
    return round(sum(counts) / len(counts), 2)


def score_run(folder: Path, sites: list[str]) -> dict:
    records = {}
    for path in folder.glob("*.json"):
        record = json.loads(path.read_text(encoding="utf-8"))
        if record["site"] in sites and not record.get("error"):
            records[record["site"]] = record
    missing = sorted(set(sites) - set(records))
    if missing:
        raise SystemExit(f"{folder.name}: no successful result for {', '.join(missing)}")
    row = _planted_row("", "", "", records)
    steps = sum(p["steps"] for r in records.values() for p in r["personas"])
    row["pages_per_tester"] = pages_per_tester(list(records.values()))
    row["seconds_per_step"] = round(sum(r["seconds"] for r in records.values()) / steps, 1)
    return row


def main(label: str) -> None:
    runs = sorted((ROOT / "eval" / "runs" / label).glob("run*"))
    print(f"{label}: {len(runs)} runs")
    for name, sites in SETS.items():
        rows = [score_run(folder, sites) for folder in runs]
        print(f"\n{name}")
        for measure in MEASURES:
            values = [r[measure] for r in rows if r[measure] is not None]
            if values:
                print(f"  {measure:17} avg {sum(values) / len(values):6.2f}   "
                      f"range {min(values)} to {max(values)}")


if __name__ == "__main__":
    main(sys.argv[1])
