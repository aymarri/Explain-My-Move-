"""Uses the app like a person would, in a real browser.

Skipped unless Playwright and a browser are installed:

    pip install playwright && playwright install chromium
"""

import os
import re
import threading

import pytest

pytest.importorskip("playwright")

from playwright.sync_api import Error, expect, sync_playwright
from werkzeug.serving import make_server

from explain_my_move.scoring import Grade
from explain_my_move.server import create_app
from tests.test_review import FOOLS_MATE
from tests.test_server import FakeEngines


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH"))
        except Error as error:
            pytest.skip(f"no browser: {error}")
        yield browser
        browser.close()


def _app(folder):
    return create_app(folder, engines=FakeEngines(), find_update=lambda: None)


@pytest.fixture
def server(tmp_path):
    server = make_server("127.0.0.1", 0, _app(tmp_path), threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()


@pytest.fixture
def page(browser, server):
    page = browser.new_page(base_url=f"http://127.0.0.1:{server.server_port}")
    problems = []
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.on("console", lambda m: problems.append(m.text) if _is_problem(m) else None)
    page.goto("/")
    yield page
    page.close()
    assert problems == []


def _is_problem(message):
    # Browsers also log refused requests, which some tests cause on purpose.
    return message.type == "error" and "Failed to load resource" not in message.text


def review(page):
    page.get_by_label("Game in PGN format").fill(FOOLS_MATE)
    page.get_by_role("button", name="Review this game").click()
    expect(page.locator(".overview")).to_be_visible()


def square(page, name, orientation="white"):
    box = page.locator(".board").bounding_box()
    x, y = "abcdefgh".index(name[0]), 8 - int(name[1])
    if orientation == "black":
        x, y = 7 - x, 7 - y
    return box["x"] + (x + 0.5) * box["width"] / 8, box["y"] + (y + 0.5) * box["height"] / 8


def test_review_step_through_and_try_another_move(page):
    review(page)
    for _ in range(4):
        page.keyboard.press("ArrowRight")
    expect(page.locator(".move-card h2")).to_have_text("2...Qh4#")
    expect(page.locator(".move-card")).to_contain_text("Checkmate!")
    page.keyboard.press("ArrowLeft")
    page.keyboard.press("ArrowLeft")
    # Drag a different second move for White.
    page.mouse.move(*square(page, "e2"))
    page.mouse.down()
    page.mouse.move(*square(page, "e3"))
    page.mouse.move(*square(page, "e4"))
    page.mouse.up()
    expect(page.locator(".move-card")).to_contain_text("Your idea")
    expect(page.locator(".move-card h2")).to_have_text("2.e4")
    page.keyboard.press("Escape")
    expect(page.locator(".trial-bar")).to_have_count(0)


def test_promotion_by_clicking(page):
    page.goto("/#/position/8%2FP6k%2F8%2F8%2F8%2F8%2F8%2FK7%20w%20-%20-%200%201")
    expect(page.locator(".board.can-move")).to_be_visible()
    page.mouse.click(*square(page, "a7"))
    page.mouse.click(*square(page, "a8"))
    page.get_by_role("button", name="Rook").click()
    expect(page.locator(".move-card h2")).to_have_text("1.a8=R")


def test_practice_from_your_own_mistakes(page):
    review(page)
    page.get_by_role("button", name="White", exact=True).click()
    expect(page.locator("#due")).to_have_text("1")
    page.get_by_role("link", name="Practice").click()
    expect(page.locator(".practice")).to_contain_text("you played 2.g4")
    expect(page.locator(".board.can-move")).to_be_visible()
    page.mouse.click(*square(page, "e2"))
    page.mouse.click(*square(page, "e4"))
    expect(page.locator(".verdict")).to_contain_text("Solved")


def test_names_from_a_game_are_shown_as_text(page):
    evil = FOOLS_MATE.replace("Ann", "<img src=x onerror=alert(1)>")
    page.get_by_label("Game in PGN format").fill(evil)
    page.get_by_role("button", name="Review this game").click()
    expect(page.locator(".overview")).to_contain_text("<img src=x")
    assert page.locator("main img").count() == 0


def test_a_bad_game_gets_a_message(page):
    page.get_by_label("Game in PGN format").fill("not a game")
    page.get_by_role("button", name="Review this game").click()
    expect(page.locator("#notice")).to_contain_text("No moves were found")


def test_an_odd_date_does_not_hide_the_games(page):
    odd = '[Date "05/12/2024"]\n' + FOOLS_MATE
    page.get_by_label("Game in PGN format").fill(odd + "\n\n" + FOOLS_MATE)
    page.get_by_role("button", name="Review this game").click()
    expect(page.locator(".found")).to_contain_text("2 games found")
    expect(page.locator(".found")).to_contain_text("Date unknown")


def test_changing_the_wording_keeps_your_place(page):
    page.goto("/#/position/")
    expect(page.locator(".board.can-move")).to_be_visible()
    page.mouse.click(*square(page, "e2"))
    page.mouse.click(*square(page, "e4"))
    expect(page.locator(".move-card h2")).to_have_text("1.e4")
    with page.expect_response("**/api/settings"):
        page.get_by_role("button", name="Intermediate").click()
    page.wait_for_timeout(200)
    expect(page.locator(".move-card h2")).to_have_text("1.e4")


def test_a_late_answer_does_not_move_the_board(page):
    review(page)
    held = []
    page.route("**/api/move", held.append)
    expect(page.locator(".board.can-move")).to_be_visible()
    page.mouse.click(*square(page, "e2"))
    page.mouse.click(*square(page, "e4"))
    expect(page.locator(".waiting")).to_be_visible()
    page.keyboard.press("ArrowRight")
    with page.expect_response("**/api/move"):
        held[0].continue_()
    page.wait_for_timeout(100)
    expect(page.locator(".move-card h2")).to_have_text("1.f3")
    expect(page.locator(".trial-bar")).to_have_count(0)


def test_finishing_a_review_keeps_your_place(page):
    held, released = [], []

    def progress(route):
        if released:
            route.continue_()
        else:
            held.append(route)

    page.route("**/api/jobs/*", progress)
    page.get_by_label("Game in PGN format").fill(FOOLS_MATE)
    page.get_by_role("button", name="Review this game").click()
    expect(page.locator(".moves li")).to_have_count(2)
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowRight")
    released.append(True)
    held[0].continue_()
    expect(page).to_have_url(re.compile("#/game/1/2$"))
    expect(page.locator(".move-card h2")).to_have_text("1...e5")


def test_every_move_is_marked_on_the_board(page):
    review(page)
    stamp = page.locator(".board .stamp")
    page.keyboard.press("ArrowRight")
    expect(stamp.locator("use")).to_have_attribute("href", "/web/marks.svg#Theory")
    expect(page.locator(".move-card .badge")).to_have_text("Theory")
    expect(page.locator(".move-card .opening")).to_have_text("Barnes Opening")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowRight")
    expect(stamp.locator("use")).to_have_attribute("href", "/web/marks.svg#Blunder")
    # It sits on the top right corner of g4, where the pawn went.
    x, y = square(page, "g4")
    size = page.locator(".board").bounding_box()["width"] / 8
    box = stamp.bounding_box()
    assert abs(box["x"] + box["width"] / 2 - (x + size / 2)) < size / 4
    assert abs(box["y"] + box["height"] / 2 - (y - size / 2)) < size / 4
    page.keyboard.press("Home")
    expect(stamp).to_have_count(0)
    # The list shows the opening moves and the blunder too.
    expect(page.locator(".moves .stamp")).to_have_count(3)


def test_the_game_plays_by_itself_until_a_key_is_pressed(page):
    review(page)
    page.keyboard.press("Space")
    expect(page.get_by_role("button", name="Pause")).to_be_visible()
    expect(page.locator(".move-card h2")).to_have_text("1...e5")
    page.keyboard.press("ArrowLeft")
    expect(page.get_by_role("button", name="Play the moves")).to_be_visible()
    page.wait_for_timeout(1400)
    expect(page.locator(".move-card h2")).to_have_text("1.f3")


def test_keys_work_with_caps_lock_on(page):
    review(page)
    page.keyboard.press("N")
    expect(page.locator(".move-card h2")).to_have_text("2.g4")
    page.keyboard.press("F")
    expect(page.locator(".table .seat").first).to_contain_text("Ann")


def test_arrows_drawn_with_the_right_button(page):
    review(page)
    page.mouse.move(*square(page, "e2"))
    page.mouse.down(button="right")
    page.mouse.move(*square(page, "e4"))
    page.mouse.up(button="right")
    expect(page.locator(".arrows path.own")).to_have_count(1)
    page.mouse.click(*square(page, "d4"), button="right")
    expect(page.locator(".arrows circle.own")).to_have_count(1)
    page.keyboard.press("ArrowRight")
    expect(page.locator(".arrows .own")).to_have_count(0)


def test_the_board_changing_during_a_drag_drops_the_piece(page):
    review(page)
    expect(page.locator(".board.can-move")).to_be_visible()
    page.mouse.move(*square(page, "e2"))
    page.mouse.down()
    page.mouse.move(*square(page, "e4"))
    page.keyboard.press("ArrowRight")
    page.mouse.up()
    page.wait_for_timeout(150)
    expect(page.locator(".figure.dragging")).to_have_count(0)
    expect(page.locator(".trial-bar")).to_have_count(0)
    expect(page.locator(".move-card h2")).to_have_text("1.f3")


def test_a_bare_position_offers_only_what_makes_sense_there(page):
    page.goto("/#/position")
    expect(page.locator(".board.can-move")).to_be_visible()
    expect(page.get_by_role("button", name="Best moves")).to_be_visible()
    expect(page.get_by_role("button", name="Next key moment")).to_be_hidden()
    expect(page.get_by_role("button", name="Play the moves")).to_be_hidden()


def test_setting_up_a_position(page):
    page.get_by_role("link", name="Set up a position").click()
    page.get_by_role("button", name="Empty board").click()
    for piece, name in (("White king", "e1"), ("Black king", "e8"), ("White rook", "a1")):
        page.get_by_role("button", name=piece).click()
        page.mouse.click(*square(page, name))
    fen = page.get_by_label("Position as FEN")
    expect(fen).to_have_value("4k3/8/8/8/8/8/8/R3K3 w - - 0 1")
    page.get_by_label("White castles long").check()
    expect(fen).to_have_value("4k3/8/8/8/8/8/8/R3K3 w Q - 0 1")
    expect(page.get_by_label("Black castles long")).to_be_disabled()
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Ask about this position").click()
    expect(page.locator(".board.can-move")).to_be_visible()
    page.mouse.click(*square(page, "a1"))
    page.mouse.click(*square(page, "a8"))
    expect(page.locator(".move-card h2")).to_have_text("1.Ra8+")
    page.go_back()
    expect(fen).to_have_value("4k3/8/8/8/8/8/8/R3K3 w Q - 0 1")


def test_an_impossible_position_says_what_is_wrong(page):
    page.goto("/#/setup")
    page.get_by_role("button", name="Black king").click()
    page.mouse.click(*square(page, "e8"))
    page.get_by_role("button", name="Ask about this position").click()
    expect(page.locator(".setup .error")).to_contain_text("king")


def test_pasting_and_dropping_a_game_anywhere(page):
    page.goto("/#/insights")
    expect(page.locator("main")).not_to_be_empty()
    page.evaluate(
        """(text) => {
          const data = new DataTransfer();
          data.setData("text", text);
          document.body.dispatchEvent(new ClipboardEvent("paste", { clipboardData: data, bubbles: true }));
        }""",
        FOOLS_MATE,
    )
    expect(page.locator(".overview")).to_be_visible()
    page.goto("/#/games")
    expect(page.locator(".game-list li")).to_have_count(1)
    page.evaluate(
        """(text) => {
          const data = new DataTransfer();
          data.items.add(new File([text], "games.pgn"));
          for (const type of ["dragenter", "dragover"]) document.body.dispatchEvent(new DragEvent(type, { dataTransfer: data, bubbles: true, cancelable: true }));
        }""",
        FOOLS_MATE,
    )
    expect(page.locator("#drop")).to_be_visible()
    page.evaluate(
        """(text) => {
          const data = new DataTransfer();
          data.items.add(new File([text], "games.pgn"));
          document.body.dispatchEvent(new DragEvent("drop", { dataTransfer: data, bubbles: true, cancelable: true }));
        }""",
        FOOLS_MATE + "\n\n" + FOOLS_MATE.replace("Ann", "Cid"),
    )
    expect(page.locator("#drop")).to_be_hidden()
    expect(page.locator(".found")).to_contain_text("2 games found")
    expect(page.locator(".found")).to_contain_text("Cid")


def test_a_game_opened_with_the_app_shows_up_in_the_open_window(page):
    expect(page.locator(".paste")).to_be_visible()
    page.request.post("/api/open", data={"pgn": FOOLS_MATE})
    expect(page.locator(".overview")).to_contain_text("Ann")


def test_settings_apply_at_once(page):
    page.get_by_role("button", name="Settings").click()
    dialog = page.locator("#settings")
    dialog.get_by_role("button", name="Blue").click()
    expect(page.locator("html")).to_have_attribute("data-board", "blue")
    dialog.get_by_role("button", name="Dark").click()
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    assert page.evaluate("getComputedStyle(document.body).backgroundColor") == "rgb(19, 21, 20)"
    dialog.get_by_label("Your player names").fill("Ann, ann_plays")
    dialog.get_by_role("button", name="Done").click()
    expect(dialog).to_be_hidden()
    page.reload()
    expect(page.locator("html")).to_have_attribute("data-board", "blue")
    page.get_by_role("button", name="Settings").click()
    expect(dialog.get_by_label("Your player names")).to_have_value("Ann, ann_plays")


def test_a_name_is_saved_however_the_settings_are_closed(page):
    page.get_by_role("button", name="Settings").click()
    page.get_by_label("Your player names").fill("Ann")
    with page.expect_response("**/api/settings"):
        page.keyboard.press("Escape")
    expect(page.locator("#settings")).to_be_hidden()
    page.get_by_role("button", name="Settings").click()
    expect(page.get_by_label("Your player names")).to_have_value("Ann")


def test_help_opens_with_a_key(page):
    expect(page.locator(".paste")).to_be_visible()
    page.keyboard.press("?")
    expect(page.locator("#help")).to_contain_text("What the marks mean")
    # Every mark has a line and an icon that is really in the picture file.
    used = page.locator("#help .stamp use").evaluate_all("uses => uses.map(u => u.href.baseVal)")
    drawn = page.evaluate("fetch('/web/marks.svg').then(r => r.text())")
    assert [u.split("#")[1] for u in used] == [grade.value for grade in Grade]
    assert all(f'id="{grade.value}"' in drawn for grade in Grade)
    page.keyboard.press("Escape")
    expect(page.locator("#help")).to_be_hidden()


def test_skipping_and_practising_one_game(page):
    review(page)
    page.get_by_role("button", name="White", exact=True).click()
    page.get_by_role("link", name="Practise 1 mistake from this game").click()
    expect(page.locator(".practice")).to_contain_text("Mistake 1 of 1 in this game")
    page.keyboard.press("h")
    expect(page.locator(".mark.focus")).to_have_count(1)
    page.get_by_role("button", name="Skip").click()
    expect(page.locator(".empty")).to_contain_text("0 of 1 solved")
    # Skipping is not a wrong answer, so it is still due and still unsolved.
    page.get_by_role("link", name="All practice").click()
    expect(page.locator(".practice")).to_contain_text("1 position to practise · 0 solved")


def test_playing_the_same_mistake_again_is_not_an_answer(page):
    review(page)
    page.get_by_role("button", name="White", exact=True).click()
    page.goto("/#/practice")
    expect(page.locator(".practice .board.can-move")).to_be_visible()
    page.mouse.click(*square(page, "g2"))
    page.mouse.click(*square(page, "g4"))
    expect(page.locator(".practice")).to_contain_text("That is the move you played in the game")
    expect(page.locator("#due")).to_have_text("1")


def test_finding_a_game_in_the_list(page):
    review(page)
    page.get_by_role("button", name="White", exact=True).click()
    page.goto("/#/games")
    rows = page.locator(".game-list li")
    expect(rows).to_have_count(1)
    page.get_by_label("Search your games").fill("nobody")
    expect(rows).to_have_count(0)
    expect(page.locator(".found-none")).to_contain_text("No game matches")
    page.get_by_label("Search your games").fill("ann")
    expect(rows).to_have_count(1)
    page.get_by_role("button", name="Won").click()
    expect(rows).to_have_count(0)
    page.get_by_role("button", name="Lost").click()
    expect(rows).to_have_count(1)
    with page.expect_download() as saved:
        page.get_by_role("link", name="Save all as PGN").click()
    assert "Qh4#" in saved.value.path().read_text()


def test_a_review_that_ends_elsewhere_is_announced(page):
    expect(page.locator(".paste")).to_be_visible()
    page.request.post("/api/review", data={"pgn": FOOLS_MATE})
    expect(page.locator("#news")).to_contain_text("Your review of Ann against Bob is ready")
    page.locator("#news").get_by_role("link", name="Open").click()
    expect(page.locator(".overview")).to_be_visible()
    expect(page.locator("#news")).to_be_hidden()


@pytest.mark.parametrize("width", [480, 700, 800, 960])
def test_nothing_is_cut_off_in_a_narrow_window(page, width):
    page.set_viewport_size({"width": width, "height": 800})
    review(page)
    for place in ("new", "games", "game/1", "game/1/3", "practice", "insights", "setup"):
        page.goto("/#/" + place)
        page.wait_for_timeout(150)
        assert page.evaluate("document.documentElement.scrollWidth") <= width, place
        box = page.get_by_role("button", name="Settings").bounding_box()
        assert box["x"] + box["width"] <= width, place


@pytest.mark.parametrize("size", [(480, 700), (800, 640), (1008, 681), (1280, 860)])
def test_the_buttons_under_the_board_share_one_row(page, size):
    page.set_viewport_size({"width": size[0], "height": size[1]})
    review(page)
    tops = page.eval_on_selector_all(
        ".controls button", "all => all.map(b => Math.round(b.getBoundingClientRect().top))"
    )
    assert len(set(tops)) == 1
