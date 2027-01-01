"""The Chat tab as an app shell, in WebKit: only the message list scrolls. Skipped without Playwright's WebKit; run it with
`uv run pytest -n 0 tests/test_chat_shell.py`. An iPhone's keyboard can't open here, so its shrinking of
the visual viewport is simulated."""

from __future__ import annotations

import threading
import urllib.request

import pytest

from ngpvan_mcp.audit import AuditLog
from ngpvan_mcp.config import Config
from ngpvan_mcp.demo.build import demo_store_path
from ngpvan_mcp.review import Review, make_server
from ngpvan_mcp.store import Store

from .test_chat import Held, _until

SIZES = [(390, 664), (390, 844), (700, 800), (844, 340), (386, 547), (669, 747)]   # the last two: a folding iPhone, closed and open
SHORT, LONG = "Who's behind pace this week?", "How did Eastside do yesterday?"   # the second brings the review card
# A visual viewport the test can set, in place of the browser's own.
FAKE_VV = """(() => { const v = new EventTarget(); v.offsetTop = 0; v.scale = 1; v.kb = 0; v.w = 0;
  Object.defineProperty(v, 'width', {get: () => v.w || innerWidth});
  Object.defineProperty(v, 'height', {get: () => innerHeight - v.kb});
  Object.defineProperty(window, 'visualViewport', {value: v}); })()"""
STATE = """() => { const b = s => { const e = document.querySelector(s), r = e && e.getBoundingClientRect();
    return r && {top: r.top, bottom: r.bottom, h: r.height} };
  const l = document.getElementById('list'), me = [...document.querySelectorAll('.msg.me')].pop();
  const last = document.getElementById('log').lastElementChild, chips = document.getElementById('chips');
  const q = [...chips.querySelectorAll('button')].pop().getBoundingClientRect();
  return {y: scrollY, doc: document.documentElement.scrollHeight, win: innerHeight, header: b('header'),
    form: b('form.ask'), list: b('#list'), pos: l.scrollTop, over: l.scrollHeight - l.clientHeight,
    q: me && me.getBoundingClientRect().top - l.getBoundingClientRect().top,
    after: chips.offsetHeight && last ? chips.getBoundingClientRect().top - last.getBoundingClientRect().bottom : null,
    chips: chips.offsetHeight, chip: q.bottom} }"""


def test_the_shell_hangs_on_the_chat_tab_and_ends_with_the_suggestions_then_the_tail(audit_path, programs):
    store = Store(demo_store_path("standard"))
    page = Review(store, programs, Config(audit_log=None), AuditLog(audit_path), "Gil M.", True)
    chat = page.chat_page(0, programs[0], "s")
    order = [chat.index(x) for x in ("id=list", "id=log", "id=chips", "id=tail", "id=ask")]
    assert order == sorted(order) and "body:has(>main.chat){position:fixed" in chat
    assert "class=chat" not in page.page("x", "", 0)                 # the other tabs scroll as pages
    store.close()


@pytest.fixture(scope="module")
def webkit():
    api = pytest.importorskip("playwright.sync_api")
    with api.sync_playwright() as pw:
        try:
            b = pw.webkit.launch()
        except api.Error as exc:
            pytest.skip(f"no WebKit: {str(exc)[:80]}")
        yield b
        b.close()


@pytest.fixture
def review(audit_path, programs):
    store = Store(demo_store_path("standard"))
    yield Review(store, programs, Config(audit_log=None), AuditLog(audit_path), "Gil M.", True)
    store.close()


@pytest.fixture
def base(review):
    httpd = make_server(review, port=0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def _locked(pg, was=None):
    s = pg.evaluate(STATE)
    assert s["y"] == 0 and s["doc"] == s["win"], s
    assert s["header"]["top"] == 0 and abs(s["form"]["bottom"] - s["win"]) < 1 and s["list"]["h"] > 120, s
    if was:
        assert s["header"] == was["header"] and s["form"] == was["form"]
    return s


def _ask(pg, q, hold=False):
    n = pg.locator(".msg.bot:not(.typing)").count()
    if hold:                                   # keep the answer back until the pending state is checked
        gate = []
        pg.route("**/chat/ask", lambda r: gate.append(r))
    pg.fill("#ask textarea", q)
    pg.click("#ask button")
    if hold:
        pg.wait_for_timeout(700)
        s = pg.evaluate(STATE)
        assert s["chips"] == 0 and abs(s["q"] - 8) < 2, s
        gate[0].continue_()
        pg.unroute("**/chat/ask")
    pg.wait_for_function("n => document.querySelectorAll('.msg.bot:not(.typing)').length > n", arg=n)
    pg.wait_for_timeout(700)
    return pg.evaluate(STATE)


@pytest.mark.parametrize("size", SIZES)
def test_only_the_list_scrolls_and_the_suggestions_follow_the_answer(webkit, base, size):
    w, h = size
    pg = webkit.new_page(viewport={"width": w, "height": h})
    pg.goto(base + "/p/0")
    was = _locked(pg)
    for q in (SHORT, LONG):
        s = _ask(pg, q, hold=True)
        assert abs(s["q"] - 8) < 2, s                                # the question stayed just under the tabs
        assert s["chips"] and 0 <= s["after"] < 20, s                # the suggestions are right under the answer
        _locked(pg, was)
        pg.evaluate("document.getElementById('list').scrollTop = 1e6")
        s = _locked(pg, was)
        assert s["pos"] > 0 and s["chip"] <= s["form"]["top"], s     # the end shows the last suggestion whole
    for spot in ("header", "form.ask", "#list"):                     # at the list's end, a wheel anywhere moves nothing
        b = pg.locator(spot).bounding_box()
        pg.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
        for dy in (600, 600) if spot == "#list" else (600, -600):
            pg.mouse.wheel(0, dy)
        pg.wait_for_timeout(250)
        _locked(pg, was)
    pg.evaluate("scrollTo(0, 500)")
    _locked(pg, was)
    before = pg.evaluate(STATE)["pos"]
    pg.locator("#list").hover()
    pg.mouse.wheel(0, -200)
    pg.wait_for_timeout(300)
    assert _locked(pg, was)["pos"] < before                          # the list itself scrolls
    pg.close()


def test_switching_tabs_turns_the_shell_off_and_on(webkit, base):
    pg = webkit.new_page(viewport={"width": 390, "height": 664})
    pg.goto(base + "/p/0")
    at = _ask(pg, LONG)["pos"]
    pg.click("nav.tabs a[data-tab=roster]")
    pg.wait_for_selector("main.roster")
    assert pg.evaluate("scrollY") == 0
    pg.mouse.move(200, 400)
    pg.mouse.wheel(0, 700)
    pg.wait_for_timeout(300)
    s = pg.evaluate("[scrollY, document.querySelector('header').getBoundingClientRect().top]")
    assert s[0] > 300 and s[1] == 0                                  # the page scrolls, the tabs stay pinned
    pg.click("nav.tabs a[data-tab=chat]")
    pg.wait_for_selector("#list")
    assert abs(_locked(pg)["pos"] - at) < 2                          # locked again, where it was left
    pg.click("nav.tabs a[data-tab=roster]")
    pg.wait_for_selector("main.roster")
    assert pg.evaluate("scrollY") == s[0]
    pg.click("nav.tabs a[data-tab=chat]")
    pg.click("a.rvall")
    pg.set_viewport_size({"width": 390, "height": 400})              # two people to review fit on a full screen
    pg.wait_for_function("() => location.search === '?part=review'")
    pg.wait_for_selector(".rvlist")
    assert pg.evaluate("[scrollY, document.documentElement.scrollHeight > innerHeight]") == [0, True]
    pg.close()


def test_the_shell_follows_a_simulated_keyboard(webkit, base):
    pg = webkit.new_page(viewport={"width": 390, "height": 664})
    pg.add_init_script(FAKE_VV)
    pg.goto(base + "/p/0")
    _ask(pg, SHORT)
    for kb, pan in ((300, 0), (300, 120), (0, 0)):
        pg.evaluate("([k, p]) => { const v = visualViewport; v.kb = k; v.offsetTop = p; "
                    "v.dispatchEvent(new Event('resize')); v.dispatchEvent(new Event('scroll')) }", [kb, pan])
        s = pg.evaluate(STATE)
        assert abs(s["header"]["top"] - pan) < 1 and abs(s["form"]["bottom"] - (pan + 664 - kb)) < 1, s
        assert s["list"]["h"] > 120 and s["y"] == 0 and abs(s["q"] - 8) < 2, s
    pg.evaluate("visualViewport.scale = 2; visualViewport.kb = 332; visualViewport.dispatchEvent(new Event('resize'))")
    assert abs(pg.evaluate(STATE)["form"]["bottom"] - 664) < 1       # a pinch zoom doesn't squeeze the page
    pg.close()


@pytest.mark.parametrize(("rests", "moved"), [(-16, False), (0, False), (40, True)])
def test_a_page_resting_above_0_is_left_there(webkit, base, rests, moved):
    """A phone's browser may rest a page above 0 to clear its toolbar; pulling it to 0 would hide the header under it."""
    pg = webkit.new_page(viewport={"width": 667, "height": 747})
    pg.add_init_script("window.moves = []; window.scrollTo = (...a) => moves.push(a);"
                       f"Object.defineProperty(window, 'scrollY', {{get: () => {rests}}})")
    pg.goto(base + "/p/0")
    pg.click("nav.tabs a[data-tab=roster]")
    pg.wait_for_selector("main.roster")
    pg.evaluate("moves.length = 0")
    pg.click("nav.tabs a[data-tab=chat]")
    pg.wait_for_selector("#list")
    pg.evaluate("visualViewport.dispatchEvent(new Event('resize'))")
    pg.wait_for_timeout(500)
    moves = pg.evaluate("moves")
    assert bool(moves) == moved and all(m == [0, 0] for m in moves), moves
    pg.close()


# -- a dropped reply -------------------------------------------------------------


def _pass_on(route):
    """Hand the request to the server without waiting for its reply, as a phone that sleeps mid answer does."""
    q = route.request
    cookie = "; ".join(f"{k['name']}={k['value']}" for k in q.frame.page.context.cookies())   # not in q.headers
    req = urllib.request.Request(q.url, q.post_data.encode(), q.headers | {"Cookie": cookie}, method="POST")
    threading.Thread(target=lambda: urllib.request.urlopen(req, timeout=30).read(), daemon=True).start()


def _send(pg, q="How many?"):
    pg.fill("#ask textarea", q)
    pg.click("#ask button")


def _landed(pg, model, text="Answer 1."):
    pg.wait_for_selector(f".msg.bot:has-text('{text}')")
    pg.wait_for_timeout(700)
    s = pg.evaluate(STATE)
    assert model.asked == 1 and pg.locator(".msg.me").count() == 1 and not pg.locator(".typing").count()
    assert abs(s["q"] - 8) < 2 and s["chips"] and 0 <= s["after"] < 20, s


@pytest.mark.parametrize("how", ["dropped", "asleep"])
def test_an_answer_lands_after_its_request_is_lost_midway(webkit, base, review, how):
    model = review.chat.model = Held()
    pg = webkit.new_page(viewport={"width": 390, "height": 844})
    pg.goto(base + "/p/0")

    def lose(route):
        _pass_on(route)
        _until(lambda: model.asked)
        if how == "dropped":
            route.abort()                       # else the request just hangs, until the page wakes
    pg.route("**/chat/ask", lose)
    _send(pg)
    pg.wait_for_timeout(2500)
    s = pg.evaluate(STATE)
    assert pg.locator(".typing").count() == 1 and s["chips"] == 0 and not pg.locator(".note").count()
    model.go.set()
    if how == "asleep":
        pg.wait_for_timeout(500)
        pg.evaluate("dispatchEvent(new Event('pageshow'))")
    _landed(pg, model)
    pg.close()


def test_a_reload_mid_answer_picks_it_up(webkit, base, review):
    model = review.chat.model = Held()
    pg = webkit.new_page(viewport={"width": 390, "height": 844})
    pg.goto(base + "/p/0")
    _send(pg)
    _until(lambda: model.asked)
    pg.reload()
    pg.wait_for_timeout(700)
    s = pg.evaluate(STATE)
    assert pg.locator(".msg.me").inner_text() == "How many?" and pg.locator(".typing").count() == 1
    assert s["chips"] == 0 and abs(s["q"] - 8) < 2, s
    model.go.set()
    _landed(pg, model)
    pg.close()


def test_a_question_that_never_got_through_can_be_sent_again(webkit, base, review):
    model = review.chat.model = Held()
    model.go.set()
    pg = webkit.new_page(viewport={"width": 390, "height": 844})
    pg.clock.install()
    pg.goto(base + "/p/0")
    pg.route("**/chat/**", lambda r: r.abort())
    _send(pg)
    pg.wait_for_timeout(300)
    assert pg.evaluate(STATE)["chips"] == 0
    for _ in range(12):
        pg.clock.fast_forward(9000)
        pg.wait_for_timeout(60)
    pg.wait_for_selector(".note:has-text('The connection dropped')")
    s = pg.evaluate(STATE)
    assert model.asked == 0 and s["chips"] and 0 <= s["after"] < 20, s
    pg.unroute("**/chat/**")
    pg.click("text=Try again")
    _landed(pg, model)
    assert not pg.locator(".note").count()
    pg.close()


def test_signed_out_says_so(webkit, base, review):
    model = review.chat.model = Held()
    pg = webkit.new_page(viewport={"width": 390, "height": 844})
    pg.goto(base + "/p/0")
    pg.route("**/chat/ask", lambda r: r.fulfill(status=200, content_type="text/html", body="<h1>Sign in</h1>"))
    _send(pg)
    pg.wait_for_selector(".note:has-text('signed out. Reload the page.')")
    pg.unroute("**/chat/ask")
    review.csrf = "restarted"
    _send(pg)
    pg.wait_for_selector(".note:has-text('This page is out of date. Reload the page.')")
    assert model.asked == 0
    pg.close()


def test_a_confirm_whose_reply_is_lost_shows_as_saved(webkit, base, review):
    pg = webkit.new_page(viewport={"width": 390, "height": 844})
    pg.goto(base + "/p/0")
    _ask(pg, "Add Dana Ruiz to the roster")
    count = lambda: review.store.one("SELECT count(*) AS n FROM decisions")["n"]  # noqa: E731
    n = count()

    def lose(route):
        route.fetch()                           # it saved
        route.abort()                           # and the reply never came
    pg.route("**/chat/confirm", lose)
    pg.click(".msg.confirm button:has-text('Confirm')")
    pg.wait_for_selector(".note:has-text('Saved as decision')")
    assert count() == n + 1 and "Not saved" not in pg.inner_text("#log")
    assert pg.locator(".msg.confirm.done").count() == 1 and not pg.locator("[data-confirm]").count()
    pg.close()


@pytest.mark.parametrize("width,across", [(386, 1), (669, 2), (1440, 2)])
def test_a_chart_gets_the_whole_column(webkit, base, width, across):
    pg = webkit.new_page(viewport={"width": width, "height": 800})
    pg.goto(base + "/p/0")
    _ask(pg, "What are people saying at the doors?")
    log, msg, pie, table = (pg.locator(s).first.bounding_box() for s in ("#log", ".msg.charted", ".chart .pie svg", ".chart .pie table"))
    assert msg["width"] == pytest.approx(min(log["width"], 680), abs=1)
    cards = [c.bounding_box() for c in pg.locator(".chart .cards > .pc").all()]
    assert sum(abs(c["y"] - cards[0]["y"]) < 1 for c in cards) == across
    if across == 1:                                                  # one card across has room for the pie beside its table
        assert pie["x"] + pie["width"] <= table["x"] and pie["y"] < table["y"] + table["height"]
    assert pg.evaluate("document.documentElement.scrollWidth") == width
    pg.close()


@pytest.mark.parametrize("width", [386, 390, 669, 783, 1440])
def test_the_picked_tab_opens_into_the_offices_it_holds(webkit, base, width):
    """One outline around both levels: the picked page's tab covers the line over the offices, so the two read as one shape."""
    pg = webkit.new_page(viewport={"width": width, "height": 800})
    for path in ("/p/0/roster", "/p/0/results", "/p/0/results?office=Harbor"):
        pg.goto(base + path)
        tab, row, top = (pg.locator(s).bounding_box() for s in ("nav.tabs a.on", ".otabs", "header .top"))
        assert row["x"] == top["x"] + pg.evaluate("parseFloat(getComputedStyle(document.querySelector('header .top')).paddingLeft)")
        assert row["x"] + 12 < tab["x"] and tab["x"] + tab["width"] < row["x"] + row["width"] - 12, (path, tab, row)
        assert tab["y"] + tab["height"] == row["y"] + 2, (path, tab, row)
        over = "([x, y]) => document.elementFromPoint(x, y).closest('nav.tabs a') !== null"
        assert pg.evaluate(over, [tab["x"] + tab["width"] / 2, row["y"] + 1]) and not pg.evaluate(over, [row["x"] + 40, row["y"] + 1])
        assert pg.evaluate("(e => e.scrollWidth <= e.clientWidth)(document.querySelector('.otabs'))"), (path, width)   # four offices fit
    pg.close()


EDGES = """() => Object.fromEntries(['header .top b', 'nav.tabs a', '#log', 'form.ask', 'form.ask textarea', 'form.ask .btn', 'main']
    .map(s => [s, document.querySelector(s)?.getBoundingClientRect()]).filter(x => x[1])
    .map(([s, r]) => [s, [r.left, r.right, r.top, r.bottom]]))"""


@pytest.mark.parametrize("width", [390, 820, 1440, 1920])
def test_every_tab_is_one_centered_column_on_a_wide_screen(webkit, base, width):
    pg = webkit.new_page(viewport={"width": width, "height": 900})
    side = (width - 800) / 2 if width > 836 else 18 if width > 640 else 10
    for path in ("/p/0", "/p/0/roster", "/p/0/results"):
        pg.goto(base + path)
        e = pg.evaluate(EDGES)
        assert e["header .top b"][0] == side and e["nav.tabs a"][2] == 6, (path, e)
        assert pg.evaluate("document.documentElement.scrollWidth") == width
        if path == "/p/0":
            assert e["#log"][:2] == [side, width - side], e
            assert e["form.ask"][:2] == [0, width], e
            box = side if width > 836 else 10
            assert e["form.ask textarea"][0] == box and abs(e["form.ask .btn"][1] - (width - box)) < 1, e
        else:
            pad = 10 if width <= 640 else 18
            assert e["main"][0] + pad == side and e["main"][1] - pad == width - side, (path, e)
    pg.close()


def test_the_shell_fits_what_shows_when_the_page_is_scaled_down_and_wider_than_the_screen(webkit, base):
    pg = webkit.new_page(viewport={"width": 1920, "height": 2142})
    pg.add_init_script(FAKE_VV)
    pg.goto(base + "/p/0")
    pg.wait_for_timeout(400)
    # the scale changes with one event, and the height settles after it
    pg.evaluate("() => { const v = visualViewport; v.w = 1864; v.scale = 0.25; v.kb = 1000;"
                " v.dispatchEvent(new Event('resize')); v.kb = 62 }")
    pg.wait_for_timeout(500)
    e = pg.evaluate(EDGES)
    assert e["form.ask"][1] == 1864 and e["form.ask"][3] == 2080 and e["form.ask .btn"][1] == 1332, e
    assert e["#log"][0] == e["header .top b"][0] == e["form.ask textarea"][0] == 532, e
    pg.close()


@pytest.mark.parametrize("width", [390, 1440])
def test_the_pages_script_styles_and_picture_all_get_past_its_own_security_policy(webkit, base, width):
    pg, wrong = webkit.new_page(viewport={"width": width, "height": 900}), []
    pg.on("console", lambda m: wrong.append(m.text) if m.type in ("error", "warning") else None)
    pg.on("pageerror", lambda e: wrong.append(str(e)))
    for path in ("/p/0", "/p/0/roster", "/p/0/roster?part=pick", "/p/0/results", "/p/0/decisions", "/p/0/account/40102"):
        pg.goto(base + path)
    pg.goto(base + "/p/0/roster")
    assert pg.evaluate("[...document.images].map(i => i.naturalWidth)") == [1116]
    office = pg.locator("nav a[data-office], a[data-office=Eastside]").first
    assert pg.evaluate("e => getComputedStyle(e).getPropertyValue('--c')", office.element_handle()).startswith("#")
    pg.click("nav a[data-tab=chat]")                                # the script switches tabs without a reload
    pg.wait_for_function("() => location.pathname === '/p/0' && document.getElementById('list')")
    assert not wrong
    pg.close()
