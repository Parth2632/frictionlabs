"""The prober presses buttons only on this computer and on hosts the owner listed as safe."""

from app.agent.prober import block_remote_writes, pages_to_probe


class Route:
    def __init__(self, url):
        self.request = type("R", (), {"method": "POST", "url": url})()
        self.did = None

    async def abort(self):
        self.did = "aborted"

    async def fallback(self):
        self.did = "sent"


async def _post(url, safe_hosts):
    route = Route(url)
    await block_remote_writes(safe_hosts)(route)
    return route.did


async def test_writes_leave_only_for_this_computer_and_listed_hosts():
    assert await _post("http://localhost:8080/a", []) == "sent"
    assert await _post("http://demo-site:8080/a", []) == "aborted"
    assert await _post("http://demo-site:8080/a", ["demo-site"]) == "sent"
    assert await _post("https://shop.example/a", ["demo-site"]) == "aborted"


def test_a_listed_host_is_not_filtered_by_wording():
    urls = ["http://demo-site/checkout/"]
    assert pages_to_probe(urls) == []
    assert pages_to_probe(urls, ["demo-site"]) == urls
