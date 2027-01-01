"""The office tabs over Roster and Results: one office at a time, picked in the address, with colours white words read on."""

from __future__ import annotations

import html
import re
import threading
from dataclasses import replace

import httpx
import pytest

from ngpvan_mcp import strays
from ngpvan_mcp.audit import AuditLog
from ngpvan_mcp.config import Config, ConfigError
from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.demo.build import demo_store_path
from ngpvan_mcp.programs import ALL_COLOR, PALETTE, contrast_with_white
from ngpvan_mcp.review import Review, make_server
from ngpvan_mcp.store import Store


@pytest.fixture
def web(programs):
    store = Store(demo_store_path("standard"))
    review = Review(store, programs, Config(audit_log=None), AuditLog(None), "Gil M.", True)
    httpd = make_server(review, port=0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    with httpx.Client(base_url=f"http://127.0.0.1:{httpd.server_address[1]}", timeout=60) as c:
        yield c, review
    httpd.shutdown()
    httpd.server_close()
    store.close()


def _main(page):
    return html.unescape(page[page.index("<main"):page.index("</main>")])


def _picked(page):
    return re.findall(r'<a class="otab on" aria-current=page data-k="[^"]*" data-office="([^"]*)"', page)


def test_an_office_shows_only_its_own_people_page_and_strays(web):
    c, _ = web
    everyone = c.get("/p/0/roster").text
    assert _picked(everyone) == [""] and all(x in _main(everyone) for x in ("Jamie Quinlan", "Dana Ruiz", "Ruth Bellamy", "Maya Kessler"))
    east = c.get("/p/0/roster?office=Eastside").text
    body = _main(east)
    assert _picked(east) == ["Eastside"] and "--oc:#b5532a" in east
    assert "Is Dana yours?" in body and "Lena Voss" in body and "Open Eastside's account page" in body
    assert not any(x in body for x in ("Is Jamie yours?", "Ruth Bellamy", "Open Harbor's", "each office's page"))
    # how accounts are made is told on an office's tab too, with the demo of the tool that makes them
    assert (body.index("Is Dana yours?") < body.index("Eastside's canvasser accounts are made on its own page") < body.index("1. Made")
            < body.index("Open Eastside's") < body.index("Click here to see a demo") < body.index("Eastside <small>8<"))
    harbor = _main(c.get("/p/0/roster?office=Harbor").text)
    assert "Walking with your people" not in harbor and "Harbor <small>9<" in harbor
    found = _main(c.get("/p/0/roster?office=Harbor&q=Dana").text)                # the search still finds everyone
    assert "<b>dana ruiz</b>" in found and "<option selected>Harbor</option>" in found and 'name=office value="Harbor"' in found
    # who to review, on the tabs: Jamie probably Northside's, Dana Eastside's
    counts = re.findall(r'data-office="([^"]*)"[^>]*><span>[^<]*</span>(?:<b>(\d+)<i> to review</i></b>)?', everyone)
    assert counts == [("", ""), ("Northside", "1"), ("Eastside", "1"), ("Harbor", "")]


def test_all_offices_shows_each_office_in_its_colour(web):
    c, _ = web
    north, east, harbor = (f' data-oc style="--oc:{x}"' for x in ("#2f63b8", "#b5532a", "#6b4aa8"))
    roster, results = (_main(c.get(f"/p/0/{x}").text) for x in ("roster", "results"))
    for office, wears in (("Northside", north), ("Eastside", east), ("Harbor", harbor)):
        assert f"<section class=panel{wears}><h3>{office} <small>" in roster
        assert f"<div class=rvrow{wears}><div class=rvwho><b>{office}</b>" in roster
        assert f'<span class="flag made"{wears}>Made on {office}\'s page</span>' in roster
        assert f"<th{wears}>{office}</th>" in results
    for page in (roster, results):          # the people to ask about, by the office they probably belong to
        assert f"{north}><div class=rvwho><b>Jamie Quinlan</b>" in page and f"{east}><div class=rvwho><b>Dana Ruiz</b>" in page
        assert f"Probably <b class=ofc{east}>Eastside</b>, from who they walk with: Lena Voss" in page
    assert re.findall(r'"rvrow outof"( data-oc style="[^"]*")', results) == [harbor]
    assert f"(<b class=ofc{harbor}>Harbor</b> turf 12)" in results


def test_an_offices_results_are_its_column_of_the_whole(web):
    c, _ = web
    whole = _main(c.get("/p/0/results").text)
    rows = [re.findall(r"<td>(?:<b>)?([^<]*)", x) for x in re.findall(r"<tr>(<td>.*?)</tr>", whole)]
    for i, office in enumerate(("Northside", "Eastside", "Harbor"), 1):
        page = _main(c.get(f"/p/0/results?office={office}").text)
        mine = [re.findall(r"<td>(?:<b>)?([^<]*)", x) for x in re.findall(r"<tr>(<td>.*?)</tr>", page)]
        assert mine == [[r[0], r[i]] for r in rows if r[i]], office
        assert f"{int(rows[-1][i]):,} doors by" in page
    harbor = _main(c.get("/p/0/results?office=Harbor").text)
    assert ["Oct 15", "477"] in [re.findall(r"<td>(?:<b>)?([^<]*)", x) for x in re.findall(r"<tr>(<td>.*?)</tr>", harbor)]
    assert "Out of target precinct <small>120 doors<" in harbor and "Needs your answer" not in harbor
    east = _main(c.get("/p/0/results?office=Eastside").text)
    assert "Out of target precinct" not in east and "Is Dana yours?" in east and "Theo Brandt" not in east
    assert "<b>373</b> doors by 1 account:" in east


def test_the_pick_goes_from_roster_to_results_and_back_and_through_a_decision(web):
    c, _ = web
    nav = lambda path: re.findall(r'data-tab=(\w+)[^>]* href="([^"]+)"', c.get(path).text.split("</header>")[0])  # noqa: E731
    for page in ("roster", "results"):
        assert nav(f"/p/0/{page}?office=Eastside") == [
            ("chat", "/p/0"), ("roster", "/p/0/roster?office=Eastside"), ("results", "/p/0/results?office=Eastside")]
    assert 'name="back" value="/p/0/roster?office=Eastside"' in c.get("/p/0/roster?office=Eastside").text
    assert 'name="back" value="/p/0/results?office=Eastside"' in c.get("/p/0/results?office=Eastside").text
    assert "class=otabs" not in c.get("/p/0").text and "class=otabs" not in c.get("/p/0/roster?part=pick").text


@pytest.mark.parametrize("asked", ["Westside", "eastside", "%3Cscript%3Ex", ""])
def test_an_office_that_isnt_one_shows_all_of_them(web, asked):
    c, _ = web
    for page in ("roster", "results"):
        got = c.get(f"/p/0/{page}?office={asked}")
        assert got.status_code == 200 and _picked(got.text) == [""] and "<script>x" not in got.text
        assert got.text.split("<script>")[0] == c.get(f"/p/0/{page}").text.split("<script>")[0]


def test_someone_with_no_likely_office_is_never_hidden_quietly(web, monkeypatch):
    c, review = web
    real = strays.find
    assert "with no likely office" not in c.get("/p/0/roster?office=Harbor").text
    monkeypatch.setattr(strays, "find", lambda *a: {u: replace(s, office=None) if u == 48801 else s for u, s in real(*a).items()})
    review.kept.got.clear()                 # the data is the same: only what reads it changed
    assert "Is Jamie yours?" in c.get("/p/0/roster").text
    for office in ("Northside", "Eastside"):
        body = _main(c.get(f"/p/0/roster?office={office}").text)
        assert "Is Jamie yours?" not in body
        assert "1 person walking with your people, with no likely office, isn't shown here. <a href=\"/p/0/roster\">See All offices" in body
        assert "1 account not counted, with no likely office, isn't shown here." in _main(c.get(f"/p/0/results?office={office}").text)


def test_every_colour_takes_white_words_and_the_settings_can_choose():
    assert all(contrast_with_white(x) >= 4.5 for x in (*PALETTE, ALL_COLOR, "#053e40")) and len(set(PALETTE)) == 10

    def program(**kw):
        return Config.from_mapping({"programs": [{"name": "P", "committee_id": 1, "offices": [f"O{i}" for i in range(12)]} | kw]}).programs[0]

    p = program()
    assert [p.color(o) for o in p.offices] == [*PALETTE, *PALETTE[:2]] and p.color(None) == ALL_COLOR
    p = program(office_colors={"O1": PALETTE[0].upper()})
    assert p.color("O1") == PALETTE[0] and p.color("O0") == PALETTE[1] and p.color("O2") == PALETTE[2]
    for bad, why in (({"X": "#2f63b8"}, "isn't an office"), ({"O1": "blue"}, "written like"), ({"O1": "#ffd400"}, "too light"),
                     ({"O1": "#fff;}"}, "written like")):
        with pytest.raises(ConfigError, match=why):
            program(office_colors=bad)


def test_picking_an_office_in_the_browser(web):
    sync = pytest.importorskip("playwright.sync_api")
    c, review = web
    with sync.sync_playwright() as pw:
        b = pw.webkit.launch()
        pg = b.new_page(viewport={"width": 1440, "height": 900})
        pg.add_init_script("const a=Element.prototype.animate;window.poured=0;Element.prototype.animate=function(...x)"
                           "{if(this.classList.contains('otab'))poured++;return a.apply(this,x)}")
        on = lambda: pg.locator(".otab.on").get_attribute("data-office")  # noqa: E731
        pg.goto(f"{c.base_url}/p/0/roster?office=Harbor")
        assert on() == "Harbor" and pg.evaluate("poured") == 0                     # never on a first load
        pg.click(".otab[data-office=Eastside]")
        pg.wait_for_selector("text=Is Dana yours?")
        pg.wait_for_function("() => location.search==='?office=Eastside'")
        assert on() == "Eastside" and pg.evaluate("poured") == 1
        line = lambda s: pg.locator(s).evaluate("e => getComputedStyle(e).borderTopColor")  # noqa: E731
        assert line("nav.tabs a.on") == line(".otabs") == "rgb(181, 83, 42)"        # one outline, in the picked office's colour
        pg.click("nav.tabs a[data-tab=results]")
        pg.wait_for_selector("main.results")
        pg.wait_for_function("() => location.href.endsWith('/results?office=Eastside')")
        assert on() == "Eastside" and pg.evaluate("poured") == 1
        pg.click(".otab[data-office=Harbor]")                                      # then Roster isn't Eastside's old page
        pg.wait_for_function("() => location.search==='?office=Harbor'")
        pg.click("nav.tabs a[data-tab=roster]")
        pg.wait_for_selector("main.roster >> text=Ruth Bellamy")
        assert on() == "Harbor" and pg.locator("text=Lena Voss").count() == 0
        pg.click("nav.tabs a[data-tab=chat]")                                      # Chat has no tabs, and Results finds the pick again
        pg.wait_for_selector("main.chat")
        assert pg.locator(".otabs").count() == 0 and line("nav.tabs a.on") == "rgb(13, 139, 139)"
        pg.click("nav.tabs a[data-tab=results]")
        pg.wait_for_selector("main.results")
        pg.wait_for_selector(".otabs")
        assert on() == "Harbor"
        pg.click("nav.tabs a[data-tab=roster]")
        pg.wait_for_selector("main.roster .sub")
        pg.click("text=Decisions")
        pg.wait_for_selector("text=Back to accounts")
        pg.click("text=Back to accounts")
        pg.wait_for_selector(".otabs")
        assert on() == "Harbor"
        pg.go_back()
        pg.wait_for_selector("text=Back to accounts")
        pg.goto(f"{c.base_url}/p/0/roster?office=Harbor")                           # a lost connection: back to what's on the page
        pg.route("**/roster?office=Eastside", lambda route: route.abort())
        pg.click(".otab[data-office=Eastside]")
        pg.wait_for_selector(".toast")
        assert on() == "Harbor" and pg.locator("main[aria-busy]").count() == 0 and pg.url.endswith("=Harbor")
        # ten offices and a long name: nothing past the window's edge but the row itself, and the pick is in view
        names = ("The Greater Northern Riverbend Valley Office", *rb.TARGET, *(f"Office {i}" for i in range(6)))
        review.programs[0] = replace(review.programs[0], offices=names)
        for width in (390, 1440):
            pg.set_viewport_size({"width": width, "height": 800})
            pg.goto(f"{c.base_url}/p/0/results?office=Office+5")
            box = pg.locator(".otab.on").bounding_box()
            assert box["x"] >= 0 and box["x"] + box["width"] <= width + 1, box
            assert pg.evaluate("document.documentElement.scrollWidth") == width
            assert box["height"] == 38
        b.close()
