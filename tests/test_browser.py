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


@pytest.fixture
def page(browser, tmp_path):
    server = make_server("127.0.0.1", 0, create_app(tmp_path, engines=FakeEngines()), threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    page = browser.new_page(base_url=f"http://127.0.0.1:{server.server_port}")
    problems = []
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.on("console", lambda m: problems.append(m.text) if _is_problem(m) else None)
    page.goto("/")
    yield page
    page.close()
    server.shutdown()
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
