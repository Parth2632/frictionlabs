"""Scores saved runs, and says how much the testers found and how much only code added.

    python eval/score_runs.py 2026-12-26

No model, browser or database: it reads eval/runs/<label>/run<N>/ with the normal scorer. A finding
with no persona behind it came from the prober or the page checks.
"""

import json
import sys
from pathlib import Path

from run_eval import planted_rows

for run in sorted((Path(__file__).parent / "runs" / sys.argv[1]).glob("run*")):
    records = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(run.glob("*.json"))]
    for suite in ("planted", "holdout"):
        rows = [r for r in records if r["suite"] == suite]
        whole = planted_rows(rows, suite)[0]
        seen = [{**r, "issues": [i for i in r["issues"] if i["personas"]]} for r in rows]
        alone = planted_rows(seen, suite)[0]
        print(f"{run.name} {suite:8} found {whole['bugs_found']:2} of {whole['bugs']}: "
              f"personas {alone['bugs_found']}, only code {whole['bugs_found'] - alone['bugs_found']}, "
              f"precision {whole['precision']:.0%}")
