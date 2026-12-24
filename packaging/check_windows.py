"""Installs the app on a Windows computer and uses it like a person would.

    pip install playwright pillow
    python packaging/check_windows.py dist/ExplainMyMove-Setup.exe pictures

It installs, reviews a game in the app's own window, opens a .pgn file, starts the
app twice, saves a game, closes the window and uninstalls. All the while it watches
for terminal windows. It changes the installed app and its data, so it is meant for
the test computers of GitHub and not for your own.
"""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import winreg
from ctypes import wintypes
from pathlib import Path

from PIL import ImageGrab
from playwright.sync_api import expect, sync_playwright

LOCAL = Path(os.environ["LOCALAPPDATA"])
APP = LOCAL / "Programs" / "Explain My Move"
DATA = LOCAL / "ExplainMyMove"
SHORTCUT = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Explain My Move.lnk"
TITLE = "Explain My Move"
DEBUG_PORT = 9333
TERMINALS = ("ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS", "PseudoConsoleWindow")

IMMORTAL = """[White "Adolf Anderssen"]
[Black "Lionel Kieseritzky"]
[Date "1851.06.21"]
[Result "1-0"]

1. e4 e5 2. f4 exf4 3. Bc4 Qh4+ 4. Kf1 b5 5. Bxb5 Nf6 6. Nf3 Qh6 7. d3 Nh5 8. Nh4 Qg5
9. Nf5 c6 10. g4 Nf6 11. Rg1 cxb5 12. h4 Qg6 13. h5 Qg5 14. Qf3 Ng8 15. Bxf4 Qf6
16. Nc3 Bc5 17. Nd5 Qxb2 18. Bd6 Bxg1 19. e5 Qxa1+ 20. Ke2 Na6 21. Nxg7+ Kd8
22. Qf6+ Nxf6 23. Be7# 1-0
"""
SHORT = '[White "Jörg Müller"]\n[Black "Bob"]\n[Result "0-1"]\n\n1. f3 e5 2. g4 Qh4# 0-1\n'

user32 = ctypes.windll.user32
EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def windows() -> dict[int, tuple[str, str]]:
    """Every visible window: handle to class and title."""
    found = {}

    @EnumProc
    def look(handle, _):
        if user32.IsWindowVisible(handle):
            kind, title = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(handle, kind, 256)
            user32.GetWindowTextW(handle, title, 256)
            found[handle] = (kind.value, title.value)
        return True

    user32.EnumWindows(look, 0)
    return found


def terminals() -> set[int]:
    return {handle for handle, (kind, _) in windows().items() if kind in TERMINALS}


class Watch:
    """Notes every terminal window that shows up, however briefly."""

    def __init__(self):
        self.before = terminals()
        self.seen = {}
        self._over = threading.Event()
        self._thread = threading.Thread(target=self._look, daemon=True)

    def _look(self):
        while not self._over.is_set():
            now = windows()
            for handle, (kind, title) in now.items():
                if kind in TERMINALS and handle not in self.before:
                    self.seen[handle] = (kind, title)
            time.sleep(0.01)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *_):
        self._over.set()
        self._thread.join()


def wait_for(what: str, test, patience: float = 60):
    end = time.monotonic() + patience
    while time.monotonic() < end:
        result = test()
        if result:
            print(f"  {what}")
            return result
        time.sleep(0.1)
    raise SystemExit(f"FAILED: {what} did not happen within {patience:.0f} seconds")


def check(what: str, true) -> None:
    if not true:
        raise SystemExit(f"FAILED: {what}")
    print(f"  {what}")


def app_windows() -> list[int]:
    return [
        handle
        for handle, (kind, title) in windows().items()
        if title == TITLE and kind.startswith("WindowsForms")
    ]


def place(window: int) -> tuple[int, int, int, int]:
    box = wintypes.RECT()
    user32.GetWindowRect(window, ctypes.byref(box))
    return box.left, box.top, box.right, box.bottom


def fits(window: int) -> bool:
    room = wintypes.RECT()
    user32.SystemParametersInfoW(0x30, 0, ctypes.byref(room), 0)
    left, top, right, bottom = place(window)
    # Windows counts an invisible frame of a few pixels as part of the window.
    slack = 10
    return (
        left >= room.left - slack
        and top >= room.top - slack
        and right <= room.right + slack
        and bottom <= room.bottom + slack
    )


def processes(name: str) -> int:
    listed = subprocess.run(
        ["tasklist", "/FI", f"IMAGENAME eq {name}", "/NH", "/FO", "CSV"],
        capture_output=True,
        text=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    ).stdout
    return listed.lower().count(name.lower())


def engines() -> int:
    return processes("stockfish-windows-x86-64-universal.exe")


def ask(path: str):
    address = (DATA / "app.address").read_text(encoding="utf-8")
    with urllib.request.urlopen(address + path) as reply:
        return json.load(reply)


def registry(path: str, name: str = "") -> str | None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            return winreg.QueryValueEx(key, name)[0]
    except OSError:
        return None


def picture(folder: Path, name: str) -> None:
    ImageGrab.grab(all_screens=True).save(folder / f"{name}.png")


def main(setup: str, pictures: str) -> None:
    shots = Path(pictures)
    shots.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp())
    os.environ["EXPLAIN_MY_MOVE_DEBUG_PORT"] = str(DEBUG_PORT)

    print("Installing")
    subprocess.run(
        [setup, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/LOG={shots / 'setup.log'}"],
        check=True,
    )
    check("the app is installed", (APP / "ExplainMyMove.exe").is_file())
    check("it is in the Start menu", SHORTCUT.is_file())
    check("Windows lists it under installed apps", TITLE in installed_apps())
    check(".pgn files belong to it", registry(r"Software\Classes\.pgn") == "ExplainMyMove.pgn")
    engine = next(APP.rglob("stockfish-windows-*.exe"))

    print("The watch for terminal windows works")
    with Watch() as control:
        # This is how version 2 started Stockfish: from an app without a terminal and
        # without telling Windows to leave the terminal window out.
        code = (
            f"import subprocess, time; subprocess.Popen([{str(engine)!r}], stdin=-1); time.sleep(4)"
        )
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        subprocess.run([str(pythonw), "-c", code])
    check(f"it sees the old fault: {list(control.seen.values())}", control.seen)
    subprocess.run(["taskkill", "/F", "/IM", engine.name], capture_output=True)

    with Watch() as watch, sync_playwright() as playwright:
        print("Starting from the Start menu")
        started = time.monotonic()
        os.startfile(SHORTCUT)
        window = wait_for("the window opens", app_windows)[0]
        check(f"it fits on the screen {place(window)}", fits(window))
        browser = wait_for("the page answers", lambda: connect(playwright), 40)
        page = browser.contexts[0].pages[0]
        expect(page.locator(".paste")).to_be_visible(timeout=30_000)
        print(f"  ready after {time.monotonic() - started:.1f} seconds")
        problems = []
        page.on("pageerror", lambda error: problems.append(str(error)))
        check("Stockfish came with it", ask("api/state")["engine"]["ready"])
        expect(page.locator("#setup")).to_be_hidden()
        time.sleep(1)
        picture(shots, "1-start")

        print("Reviewing a game")
        page.get_by_label("Game in PGN format").fill(IMMORTAL)
        page.get_by_role("button", name="Review this game").click()
        expect(page.locator(".overview")).to_be_visible(timeout=180_000)
        for _ in range(36):
            page.keyboard.press("ArrowRight")
        expect(page.locator(".move-card h2")).to_have_text("18...Bxg1")
        time.sleep(0.5)
        picture(shots, "2-review")
        page.get_by_role("button", name="Best moves").click()
        expect(page.locator(".ideas")).to_be_visible(timeout=30_000)
        check("Stockfish is at work", engines() > 0)

        print("Opening a .pgn file")
        file = work / "Jörg & Bob's game.pgn"
        file.write_bytes(SHORT.encode("cp1252"))
        user32.ShowWindow(window, 6)  # minimized
        os.startfile(file)
        expect(page.locator(".overview")).to_contain_text("Jörg Müller", timeout=60_000)
        wait_for("the window comes back up", lambda: not user32.IsIconic(window), 10)
        wait_for("only one copy keeps running", lambda: processes("ExplainMyMove.exe") == 1, 15)
        check("there is one window", app_windows() == [window])
        os.startfile(SHORTCUT)
        time.sleep(3)
        check("a second start opens no second window", app_windows() == [window])

        for where, name in (("insights", "4-insights"), ("setup", "5-setup")):
            page.evaluate(f"location.hash = '#/{where}'")
            time.sleep(1.5)
            picture(shots, name)
        check(f"the page had no errors {problems}", not problems)

        print("Saving a game")
        page.evaluate("location.hash = '#/game/2'")
        link = page.get_by_role("link", name="Save as PGN")
        expect(link).to_be_visible()
        # Playwright takes over downloads while it is connected, so it has to leave
        # before the page follows the link.
        link.evaluate("(link) => { setTimeout(() => link.click(), 3000); }")
        browser.close()
        dialog = wait_for("Windows asks where", lambda: save_dialog(window), 20)
        time.sleep(1)
        picture(shots, "3-save")
        saved = work / "saved.pgn"
        fill_in(dialog, str(saved))
        wait_for("the game is saved", lambda: saved.is_file() and saved.stat().st_size, 15)
        check("it is the right one", "Qh4#" in saved.read_text(encoding="utf-8"))

        print("Closing the window")
        user32.PostMessageW(window, 0x0010, 0, 0)  # WM_CLOSE
        wait_for("the app ends", lambda: processes("ExplainMyMove.exe") == 0, 20)
        wait_for("Stockfish ends", lambda: engines() == 0, 10)
        size = json.loads((DATA / "window.json").read_text(encoding="utf-8"))
        check(f"it remembers its size {size}", size["width"] >= 480)
        check("there were no problems to write down", not log_text())
    check(f"no terminal window showed up {list(watch.seen.values())}", not watch.seen)

    print("Installing over it, as an update does")
    subprocess.run([setup, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], check=True)
    os.startfile(SHORTCUT)
    window = wait_for("the window opens again", app_windows)[0]
    wait_for("the games are still there", lambda: len(ask("api/games")["games"]) == 2, 20)
    user32.PostMessageW(window, 0x0010, 0, 0)
    wait_for("the app ends", lambda: processes("ExplainMyMove.exe") == 0, 20)

    print("Uninstalling")
    subprocess.run([str(APP / "unins000.exe"), "/VERYSILENT", "/SUPPRESSMSGBOXES"], check=True)
    wait_for("the app is gone", lambda: not APP.exists(), 60)
    check("the Start menu entry is gone", not SHORTCUT.exists())
    check(".pgn files are free again", registry(r"Software\Classes\.pgn") is None)
    check("the saved games are kept", (DATA / "library.db").is_file())
    check("the rest is cleaned up", not (DATA / "window").exists())
    print("Everything works")


def connect(playwright):
    try:
        browser = playwright.chromium.connect_over_cdp(f"http://127.0.0.1:{DEBUG_PORT}")
    except Exception as error:
        connect.problem = error
        return None
    return browser if browser.contexts and browser.contexts[0].pages else None


def save_dialog(owner: int) -> int | None:
    for handle, (kind, _) in windows().items():
        if kind == "#32770" and user32.GetWindow(handle, 4) == owner:
            return handle
    return None


def fill_in(dialog: int, name: str) -> None:
    """Types a file name into the usual Save dialog and presses Save."""
    boxes = []

    @EnumProc
    def look(handle, _):
        kind = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(handle, kind, 256)
        if kind.value == "Edit" and user32.IsWindowVisible(handle):
            boxes.append(handle)
        return True

    user32.EnumChildWindows(dialog, look, 0)
    user32.SendMessageW(boxes[0], 0x000C, 0, ctypes.c_wchar_p(name))  # WM_SETTEXT
    user32.PostMessageW(dialog, 0x0111, 1, 0)  # its Save button


def installed_apps() -> list[str]:
    names = []
    path = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
        for number in range(winreg.QueryInfoKey(key)[0]):
            names.append(registry(path + "\\" + winreg.EnumKey(key, number), "DisplayName"))
    return names


def log_text() -> str:
    file = DATA / "app.log"
    text = file.read_text(encoding="utf-8") if file.is_file() else ""
    if text:
        print(text)
    return text


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except BaseException:
        picture(Path(sys.argv[2]), "failed")
        print("Windows:", *windows().values(), sep="\n  ")
        print("Last problem with the page:", getattr(connect, "problem", None))
        log_text()
        raise
