"""Replay saved runs and score them again without the findings that did not happen again.

    python eval/replay_eval.py baseline path/to/eval/runs
"""

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "eval"))

from app.agent.runner import replay_verdicts  # noqa: E402
from app.analysis.replay_check import DROPPED  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.db.session import _session_factory  # noqa: E402
from app.models import Project, TestRun  # noqa: E402


async def filter_record(db, record: dict) -> tuple[list[dict], dict]:
    test_run = db.get(TestRun, record["test_run_id"])
    url = db.get(Project, test_run.project_id).base_url
    dropped, counts = set(), {}
    for point, verdict in await replay_verdicts(db, get_settings(), test_run.id, url):
        counts[verdict] = counts.get(verdict, 0) + 1
        if verdict == DROPPED:
            dropped.add((point.page_url, point.category, point.element_desc))
    kept = [i for i in record["issues"]
            if (i["page"], i["category"], i["element"]) not in dropped]
    return kept, counts


async def main(label: str, runs_dir: Path) -> None:
    with _session_factory()() as db:
        for path in sorted((runs_dir / label).glob("run*/*.json")):
            record = json.loads(path.read_text(encoding="utf-8"))
            record["issues"], counts = await filter_record(db, record)
            out = runs_dir / f"{label}-replay" / path.relative_to(runs_dir / label)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(record, indent=2), encoding="utf-8")
            print(path.parent.name, record["site"], counts, flush=True)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], Path(sys.argv[2])))
