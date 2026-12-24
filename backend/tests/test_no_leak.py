import json
import re
from pathlib import Path

from app.agent import prompts

EVAL = Path(__file__).parents[2] / "eval"


def test_no_prompt_quotes_a_planted_bug():
    """A prompt that names a benchmark control hands the model the answer."""
    quoted = set()
    for file in (EVAL / "ground_truth").glob("*.json"):
        for bug in json.loads(file.read_text(encoding="utf-8"))["bugs"]:
            quoted.update(q.lower() for q in re.findall(r"'([A-Z][^']{4,})'", bug["element"]))
    assert quoted, "expected quoted control names in the answer keys"
    for prompt in Path(prompts.__file__).parent.glob("*.txt"):
        text = prompt.read_text(encoding="utf-8").lower()
        assert not [q for q in quoted if q in text], prompt.name
