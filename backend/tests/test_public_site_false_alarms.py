"""Two things reported on real public sites that were not faults there."""

from app.agent.actions import execute
from app.agent.perception import perceive
from app.agent.prober import Prober
from app.analysis.probe_checks import probe_findings
from app.schemas.actions import Click


async def test_a_page_that_failed_to_load_is_not_a_dead_end(page):
    from app.agent.devtools import ErrorLog

    async def serve(route):
        if route.request.url.endswith("/gone"):
            await route.abort("connectionreset")
        else:
            await route.fulfill(content_type="text/html", body='<title>S</title><a href="/gone">Bugs</a>')

    await page.route("**/*", serve)
    prober = Prober(type("B", (), {"page": page, "errors": ErrorLog(page)})())
    await prober.probe_page("http://localhost/start")
    assert [f for f in probe_findings(prober.records) if f["category"] == "dead_end"] == []


async def test_a_skip_link_hidden_until_focused_is_not_called_covered(page, agent_settings):
    await page.set_content(
        '<a href="#b" style="position:absolute;top:0;left:0;width:1px;height:1px;overflow:hidden">'
        'Skip to body</a><div style="position:fixed;top:0;left:0;width:200px;height:50px">bar</div>'
        '<main id="b">text</main>')
    element = next(e for e in (await perceive(page)).elements if e.name == "Skip to body")
    result = await execute(page, Click(type="click", id=element.id), agent_settings)
    assert not result.ok and "covered by another element" not in result.message


def test_back_to_the_same_screen_with_another_map_position_is_back():
    def record(back_url, back_lines):
        return {"probe": "navigate", "page": "/d", "control": 'link "History"', "errors": [],
                "before": {"url": "http://s/d", "lines": ["Directions"]},
                "after": {"url": "http://s/h#map=5/1", "lines": ["History"], "controls": 3},
                "back": {"url": back_url, "lines": back_lines}}

    assert probe_findings([record("http://s/d#map=5/2", ["Directions"])]) == []
    assert probe_findings([record("http://s/d#step2", ["Something else"])])
    assert probe_findings([record("http://s/elsewhere", ["Directions"])])


def test_one_blocked_script_is_one_finding_however_many_pages_load_it():
    def mixed(page: str, control: str) -> dict:
        # The browser names the loading page, and the text is cut at 200 characters.
        text = (f"Mixed Content: The page at 'https://shop.test{page}' was loaded over HTTPS, "
                "but requested an insecure script 'http://cdn.test/jquery.min.js'. "
                "This request has been blocked; the content must be served over HTTPS.")[:200]
        return {"probe": "back", "page": "/", "control": control,
                "errors": [{"kind": "script", "text": text}]}

    found = probe_findings([mixed("/", 'link "Home"'), mixed("/catalogue/a-very-long-book-name/index.html",
                                                             'link "A book"')])
    assert len(found) == 1
