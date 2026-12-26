"""The report marks the broken control on its screenshot, and its advice fits the fault."""

from app.agent.perception import element_boxes, perceive
from app.analysis.fixes import suggested_fix
from app.analysis.report import box_for


def test_a_page_with_no_way_on_is_told_to_add_one_not_to_make_a_button_respond():
    for said in ('leads to a page with nothing to click.', 'The page has no links, buttons or fields.'):
        assert "link back" in suggested_fix("dead_end", said)
    assert "respond" in suggested_fix("dead_end", 'Clicking "Save" did nothing.')


async def test_boxes_are_fractions_of_the_screen_and_find_their_finding(page):
    await page.set_viewport_size({"width": 1000, "height": 500})
    await page.set_content('<body style="margin:0"><button style="position:absolute;left:100px;top:50px;'
                           'width:200px;height:100px">Save</button>'
                           '<button style="position:absolute;left:500px;top:250px;width:100px;'
                           'height:50px"></button><a href="#" style="position:absolute;top:900px">Far</a>')
    obs = await perceive(page)
    boxes = await element_boxes(page, obs)
    assert [b["name"] for b in boxes] == ["Save", ""]  # what is off screen is not in the picture
    assert box_for('button "Save"', boxes) == [0.1, 0.1, 0.2, 0.2]
    unnamed = boxes[1]
    near = f' near "{unnamed["context"]}"' if unnamed["context"] else ""
    assert box_for(f"button with no accessible name{near}", boxes) == [0.5, 0.5, 0.1, 0.1]
    assert box_for('link "Elsewhere"', boxes) is None
