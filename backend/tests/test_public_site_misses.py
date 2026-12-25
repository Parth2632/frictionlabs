"""Three false or repeated findings seen on real public sites, reduced to their shapes."""

from types import SimpleNamespace

from app.agent.perception import perceive
from app.analysis.aggregator import DEAD_END, cluster_key, detect


async def test_a_link_named_by_something_inside_it_is_not_unnamed(page):
    await page.set_content('<a href="#"><div title="upvote" style="width:9px;height:9px"></div></a>'
                           '<a href="#"><span aria-label="Close" style="display:inline-block;'
                           'width:9px;height:9px"></span></a>')
    obs = await perceive(page)
    assert [e.name for e in obs.elements] == ["upvote", "Close"]


async def test_a_page_built_in_shadow_dom_is_not_called_a_dead_end(page):
    await page.set_content('<div id="host"></div><script>document.getElementById("host")'
                           '.attachShadow({mode: "open"}).innerHTML = "<a href=#>Books</a>"</script>')
    obs = await perceive(page)
    step = SimpleNamespace(id=1, idx=0, url="http://localhost/", action={"type": "wait"},
                           outcome="ok: x", signals=obs.signals())
    assert not [f for f in detect(0, [step]) if f.category == DEAD_END]


def test_one_script_error_seen_on_two_pages_is_one_issue():
    said = "The page at 'https://a.example/{}' requested an insecure script 'http://cdn/x.js'."
    first = SimpleNamespace(page="/", category="code_error", key=said.format(""))
    second = SimpleNamespace(page="/b", category="code_error", key=said.format("b"))
    other = SimpleNamespace(page="/b", category="code_error", key="y is not defined")
    assert cluster_key(first) == cluster_key(second) != cluster_key(other)
    button = SimpleNamespace(page="/b", category="vague_error", key="save")
    assert cluster_key(button) == ("/b", "vague_error", "save")
