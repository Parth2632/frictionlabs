"""A page behind a login answers 401 or 403. That is the wall doing its job, not a broken page."""

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.agent.pagecheck import page_checks
from app.agent.prober import probe
from app.agent.quick import crawl
from app.analysis.probe_checks import probe_findings


class Site(BaseHTTPRequestHandler):
    def do_GET(self):
        wall = self.path == "/members"
        self.send_response(401 if wall else 200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"<body>Not authorised</body>" if wall else
                         b'<html lang="en"><title>Home</title>'
                         b'<main><a href="/members">Members</a></main></html>')

    def log_message(self, *args):
        pass


@pytest.fixture
def walled():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()


async def test_a_quick_check_says_nothing_about_a_page_behind_a_login(walled, agent_settings):
    pages, found = await crawl(walled, agent_settings)
    assert pages == [walled] and found == []
    assert await page_checks([walled, walled + "members"]) == []


async def test_a_link_to_a_login_wall_is_not_a_dead_end(walled):
    found = probe_findings(await probe([walled, walled + "members"]))
    assert [f for f in found if f["category"] == "dead_end"] == []
