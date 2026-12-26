"""False reports from twelve public sites: a data feed and a slow page called dead ends, and one
header control reported once for every page that carries it."""

import pytest

from app.agent.prober import Prober
from app.agent.quick import crawl
from app.analysis.probe_checks import probe_findings

SLOW = ('<title>S</title><p>Loading</p><script>setTimeout(() => '
        'document.body.insertAdjacentHTML("beforeend", \'<a href="/">Home</a>\'), 1500)</script>')


FEED = ("application/rss+xml", "<rss><channel/></rss>")


@pytest.mark.parametrize("kind, body", [FEED, ("text/html", SLOW)])
async def test_a_feed_or_a_page_still_drawing_is_not_a_dead_end(page, kind, body):
    from app.agent.devtools import ErrorLog

    async def serve(route):
        if route.request.url.endswith("/next"):
            await route.fulfill(content_type=kind, body=body)
        else:
            await route.fulfill(content_type="text/html", body='<title>A</title><a href="/next">Updates</a>')

    await page.route("**/*", serve)
    prober = Prober(type("B", (), {"page": page, "errors": ErrorLog(page)})())
    await prober.probe_page("http://localhost/start")
    assert [f for f in probe_findings(prober.records) if f["category"] == "dead_end"] == []


async def test_a_control_on_every_page_is_reported_once(serve_dir, agent_settings):
    head = '<header><button></button></header>'
    url = serve_dir({"index.html": head + '<a href="/b.html">Two</a>',
                     "b.html": head + '<a href="/index.html">One</a>'})
    pages, found = await crawl(url + "/", agent_settings)
    assert len(pages) >= 2
    [only] = [f for f in found if f["category"] == "unlabelled_control"]
    assert "pages" in only["description"]
