"""A page that stays blank, or errors, because we held back its request is not the site's fault."""

from app.agent import netguard
from app.agent.devtools import ErrorLog
from app.agent.prober import Prober, block_remote_writes
from app.agent.quick import crawl
from app.analysis.probe_checks import probe_findings

# Draws itself only after a POST is answered, and complains when it is not, like a bot check.
GATE = ('<title>G</title><script>fetch("/pass", {method: "POST"})'
        '.then(() => document.body.innerHTML = "<a href=/>Home</a>")'
        '.catch(e => console.error("Could not send: " + e))</script>')


async def test_the_prober_does_not_blame_a_site_for_what_holding_a_request_caused(page):
    async def serve(route):
        body = GATE if route.request.url.endswith("/next") else '<title>A</title><a href="/next">Projects</a>'
        await route.fulfill(content_type="text/html", body=body)

    prober = Prober(type("B", (), {"page": page, "errors": ErrorLog(page)})())
    await page.route("**/*", serve)
    await page.route("**/*", block_remote_writes([], prober.on_held))
    await prober.probe_page("http://site.test/start")
    assert probe_findings(prober.records) == []


async def test_quick_check_does_not_call_a_held_page_a_dead_end(serve_dir, agent_settings, monkeypatch):
    monkeypatch.setattr(netguard, "LOCAL_HOSTS", ())
    url = serve_dir({"index.html": '<title>A</title><a href="/gate.html">Projects</a>', "gate.html": GATE})
    pages, found = await crawl(url + "/", agent_settings)
    assert len(pages) == 2 and found == []
