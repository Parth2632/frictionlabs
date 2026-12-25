"""The app has no login and the database has a published password, so it must not be reachable
from other machines."""

import re
from pathlib import Path


def test_every_published_port_is_bound_to_this_computer():
    compose = (Path(__file__).parents[2] / "docker-compose.yml").read_text(encoding="utf-8")
    published = re.findall(r'^\s*- "([\d.]*:?\d+:\d+)"', compose, re.M)
    assert len(published) == 4
    assert [p for p in published if not p.startswith("127.0.0.1:")] == []
