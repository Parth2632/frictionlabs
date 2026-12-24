"""What the prober adds to saved runs, with no model: probe the pages each run reached and score
the run again with the probe findings added.

    python eval/probe_eval.py baseline
"""

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "eval"))

from sqlalchemy import select  # noqa: E402

from app.agent.prober import probe  # noqa: E402
from app.analysis.probe_checks import probe_findings  # noqa: E402
from app.db.session import _session_factory  # noqa: E402
from app.models import PersonaRun, Step  # noqa: E402


def pages_reached(test_run_id: int) -> list[str]:
    with _session_factory()() as db:
        runs = db.scalars(select(PersonaRun.id).where(PersonaRun.test_run_id == test_run_id))
        query = select(Step.url).where(Step.persona_run_id.in_(list(runs))).order_by(Step.id)
        return list(dict.fromkeys(url.split("#")[0] for url in db.scalars(query)))


def main(label: str, runs_dir: Path) -> None:
    for path in sorted((runs_dir / label).glob("run*/*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        found = probe_findings(asyncio.run(probe(pages_reached(record["test_run_id"]))))
        record["issues"] += [{**f, "personas": [], "severity": 2} for f in found]
        out = runs_dir / f"{label}-probe" / path.relative_to(runs_dir / label)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(record, indent=2), encoding="utf-8")
        print(path.parent.name, record["site"], len(found), "probe findings", flush=True)


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "eval" / "runs")
