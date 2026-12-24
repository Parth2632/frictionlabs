from types import SimpleNamespace

from app.agent.devtools import ErrorLog
from app.analysis.aggregator import FAILED_REQ, detect

SITE = "http://shop.example.test/"
PAGE = """<label>Email <input></label><input type="password" aria-label="Password">
<button onclick="localStorage.setItem('cart', 'x'); document.querySelector('input').value='';
  fetch('/api/users/a1b2c3d4e5f6a7b8c9?token=hunter2', {method: 'POST', body: 'pw=hunter2'});
  history.pushState({}, '', '#sent'); document.body.append('Saved')">Go</button>"""


async def test_an_action_is_recorded_without_any_secret(page):
    async def serve(route):
        if route.request.url == SITE:
            await route.fulfill(content_type="text/html", body=PAGE)
        else:
            await route.fulfill(status=422, body="")

    log = ErrorLog(page)
    await page.route("**/*", serve)
    await page.goto(SITE)
    await page.fill("input", "sam@example.test")
    await page.fill("input[type=password]", "hunter2")
    await log.start_action()
    await page.click("button")
    record = await log.finish_action()
    assert record["requests"] == [{"method": "POST", "path": "/api/users/:id", "status": 422}]
    assert record["storage"] == ["local:cart"]
    assert record["emptied"] == ["Email"] and record["history"] == 1
    assert "Saved" in " ".join(record["text_added"])
    assert "hunter2" not in str(record) and "sam@" not in str(record)


def _step(added):
    record = {"requests": [{"method": "POST", "path": "/api/x", "status": 409}],
              "text_added": added, "alerts": []}
    return SimpleNamespace(id=1, url=SITE, outcome="ok: x", action={"type": "click"},
                           signals={"target": {"role": "button", "name": "Join"},
                                    "devtools": record})


def test_a_refusal_is_reported_only_when_the_page_does_not_explain_it():
    assert [f.category for f in detect(1, [_step([])])] == [FAILED_REQ]
    assert [f.category for f in detect(1, [_step(["Something went wrong"])])] == [FAILED_REQ]
    assert detect(1, [_step(["That username is already taken, please choose another"])]) == []
