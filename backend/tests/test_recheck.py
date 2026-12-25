"""A finding counts as proved only if a fresh, untouched load of the page shows it again."""

from app.agent.recheck import CHECKED, proof_of, recheck

PAGE = """<a href="#"><span style="display:inline-block;width:9px;height:9px"></span></a>
<button style="position:absolute;top:100px;left:10px">Search</button>
<div style="position:absolute;top:90px;left:0;width:200px;height:60px;background:#eee"></div>
<button style="position:absolute;top:300px;left:10px">Help</button>"""
EMPTY = "<p>Nothing here</p>"
SHADOW = ('<div id="h"></div><script>document.getElementById("h").attachShadow({mode:"open"})'
          '.innerHTML="<a href=#>Books</a>"</script>')


async def test_only_what_is_still_there_is_proved(page, serve_dir):
    site = serve_dir({"a.html": PAGE, "empty.html": EMPTY, "shadow.html": SHADOW})

    async def there(path, category, element):
        await page.goto(f"{site}/{path}")
        return await recheck(page, category, element)

    assert await there("a.html", "unlabelled_control", 'link with no accessible name near "x"')
    assert await there("a.html", "unlabelled_control", "3 links with no accessible name (near: )")
    assert await there("a.html", "unlabelled_control", "checkbox with no accessible name") is False
    assert await there("a.html", "obscured_element", 'button "Search"')
    assert await there("a.html", "obscured_element", 'button "Help"') is False
    assert await there("empty.html", "dead_end", "page with no links, buttons or fields")
    assert await there("shadow.html", "dead_end", "page with no links, buttons or fields") is False
    # Nothing a page load can settle.
    assert await there("a.html", "vague_error", 'error message "Oops"') is None


async def test_proof_marks_only_the_findings_seen_again(serve_dir):
    site = serve_dir({"a.html": PAGE})
    found = [("unlabelled_control", f"{site}/a.html", 'link with no accessible name near "x"'),
             ("obscured_element", f"{site}/a.html", 'button "Help"'),
             ("vague_error", f"{site}/a.html", 'error message "Oops"'),
             ("unlabelled_control", f"{site}/gone.html", "link with no accessible name")]
    assert await proof_of(found) == [CHECKED, None, None, None]


async def test_a_button_switched_off_by_its_own_wrapper_is_not_covered(page):
    # A footer accordion that only opens on phones: the click lands on the heading around it.
    await page.set_content('<h2><button style="pointer-events:none;width:200px">Products</button></h2>')
    assert await recheck(page, "obscured_element", 'button "Products"') is False
