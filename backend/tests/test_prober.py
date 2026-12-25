from app.agent.perception import Element
from app.agent.prober import Prober, safe_to_follow
from app.analysis.probe_checks import probe_findings

SITE = "http://localhost/form"
PAGE = """<form onsubmit="return false"><label>Name <input></label>
<label>Kind <select onchange="document.querySelector('input').value=''"><option>a</option>
<option>b</option></select></label><button>Continue</button></form>"""


def test_on_real_sites_only_harmless_links_are_followed():
    url = "https://shop.example/"
    link = Element(1, "link", "About us", "")
    assert safe_to_follow(link, "/about", url)
    assert not safe_to_follow(Element(1, "link", "Buy now", ""), "/item", url)
    assert not safe_to_follow(link, "/account/delete?id=3", url)
    assert not safe_to_follow(link, "https://other.example/", url)
    assert not safe_to_follow(Element(2, "button", "About us", ""), "/about", url)


async def test_probing_a_form_finds_the_silent_button_and_the_wiped_field(page):
    async def serve(route):
        await route.fulfill(content_type="text/html", body=PAGE)

    class Browser:
        def __init__(self):
            from app.agent.devtools import ErrorLog
            self.page, self.errors = page, ErrorLog(page)

    await page.route("**/*", serve)
    prober = Prober(Browser())
    await prober.probe_page(SITE)
    found = {(f["category"], f["element"]) for f in probe_findings(prober.records)}
    assert ("vague_error", 'button "Continue"') in found
    assert any(category == "data_loss" for category, _ in found)
    assert all(f["description"].startswith("Found by probe: ")
               for f in probe_findings(prober.records))


async def _probe(page, pages: dict):
    from app.agent.devtools import ErrorLog

    async def serve(route):
        path = "/" + route.request.url.split("/", 3)[3].split("?")[0]
        await route.fulfill(content_type="text/html", body=pages.get(path, ""))

    browser = type("B", (), {"page": page, "errors": ErrorLog(page)})()
    await page.route("**/*", serve)
    prober = Prober(browser)
    await prober.probe_page("http://localhost/start")
    return {f["category"] for f in probe_findings(prober.records)}


async def test_fields_get_values_of_their_own_kind_so_the_form_moves_on(page):
    # The browser refuses "Probe text" as an email address, and the next page was never seen.
    pages = {"/start": '<form action="/next"><label>Email <input type="email" required></label>'
                       '<label>Password <input type="password" required></label>'
                       "<button>Continue</button></form>",
             "/next": "<p>All done</p>"}
    assert "dead_end" in await _probe(page, pages)


async def test_controls_inside_a_tab_are_pressed_too(page):
    pages = {"/start": '<div role="tablist"><button role="tab" aria-selected="true">One</button>'
                       '<button role="tab" onclick="document.getElementById(\'two\').hidden=false">'
                       'Two</button></div><div id="two" hidden><a href="/export">Export</a></div>',
             "/export": "<p>Your file</p>"}
    assert "dead_end" in await _probe(page, pages)


async def test_a_sent_form_coming_back_empty_is_not_lost_data(page):
    pages = {"/start": '<form action="/thanks"><label>Email <input type="email" name="e" '
                       'autocomplete="off"></label><button>Subscribe</button></form>',
             "/thanks": '<p>Thanks</p><a href="/start">Back</a>'}
    assert "data_loss" not in await _probe(page, pages)


def _form(message):
    return ('<form onsubmit="event.preventDefault(); document.getElementById(\'m\').textContent = '
            f'this.n.value.length > 40 ? \'{message}\' : \'Saved\'">'
            '<label>Name <input name="n" maxlength="999"></label><button>Save</button></form>'
            '<p id="m" role="alert"></p>')


async def _after_long_entry(page, message) -> list[str]:
    from app.agent.devtools import ErrorLog

    async def serve(route):
        await route.fulfill(content_type="text/html", body=_form(message))

    await page.route("**/*", serve)
    prober = Prober(type("B", (), {"page": page, "errors": ErrorLog(page)})())
    await prober.probe_page("http://localhost/start")
    return [f["description"] for f in probe_findings(prober.records)
            if "very long entry" in f["description"]]


async def test_a_very_long_entry_that_is_refused_without_a_reason_is_reported(page):
    assert await _after_long_entry(page, "Error 422")


async def test_a_long_entry_refused_with_a_reason_is_not(page):
    assert await _after_long_entry(page, "Name must be 40 characters or fewer") == []
