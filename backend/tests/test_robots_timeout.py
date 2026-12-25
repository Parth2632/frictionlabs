"""A site that never answers must not freeze a run."""

import socket
import time

from app.agent import browser


async def test_a_silent_robots_file_gives_up(monkeypatch):
    monkeypatch.setattr(browser, "ROBOTS_TIMEOUT", 1)
    with socket.socket() as server:  # accepts connections and never replies
        server.bind(("127.0.0.1", 0))
        server.listen()
        started = time.monotonic()
        assert await browser.robots_allows(f"http://127.0.0.1:{server.getsockname()[1]}/page")
        assert time.monotonic() - started < 5
