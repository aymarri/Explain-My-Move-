"""The app's own window on Windows.

WebView2, the part of Edge that shows web pages inside other apps, draws the page.
Windows 10 and 11 come with it. Where it is missing, and on other systems, the app
opens in a browser instead. See `__main__`.
"""

from __future__ import annotations

import contextlib
import ctypes
import json
import logging
import os
import threading
import time
from collections.abc import Callable
from pathlib import Path

log = logging.getLogger(__name__)

TITLE = "Explain My Move"
APP_ID = "Ammar.ExplainMyMove"  # also in packaging/ExplainMyMove.iss
SIZE, SMALLEST = (1280, 860), (480, 560)
PATIENCE = 25  # seconds the page gets to appear before a browser is used
_BACKGROUND = {"light": "#f5f6f4", "dark": "#131514"}  # --page in app.css

_WEBVIEW2 = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
_SW_RESTORE = 9
_YES_NO, _WARNING, _ERROR, _SECOND_BUTTON, _TO_FRONT = 0x4, 0x30, 0x10, 0x100, 0x10000
_NO = 7


def available() -> bool:
    """Whether this computer can show the window."""
    if os.name != "nt" or not _has_webview2():
        return False
    try:
        import webview  # noqa: F401
    except Exception:
        log.warning("The window cannot be used", exc_info=True)
        return False
    return True


def _has_webview2() -> bool:
    import winreg

    places = (
        (winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\WOW6432Node\\" + _WEBVIEW2),
        (winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\" + _WEBVIEW2),
        (winreg.HKEY_CURRENT_USER, "Software\\" + _WEBVIEW2),
    )
    for root, name in places:
        with contextlib.suppress(OSError), winreg.OpenKey(root, name) as key:
            if winreg.QueryValueEx(key, "pv")[0] not in ("", "0.0.0.0"):
                return True
    return False


def prepare() -> None:
    """Tells Windows which app this is, so the taskbar groups and names it properly.

    The named mutex lets the installer notice that the app is running.
    """
    if os.name == "nt":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        ctypes.windll.kernel32.CreateMutexW(None, False, "ExplainMyMove")


def let_others_come_to_the_front() -> None:
    """Windows only lets the app the user just started put a window in front."""
    if os.name == "nt":
        ctypes.windll.user32.AllowSetForegroundWindow(-1)


def show_error(text: str) -> None:
    """The installed app has no terminal, so a problem at the start needs a message box."""
    if os.name == "nt":
        ctypes.windll.user32.MessageBoxW(None, text, TITLE, _ERROR | _TO_FRONT)


class AppWindow:
    def __init__(self, folder: Path, theme: str, is_busy: Callable[[], bool]):
        self._folder = folder
        self._theme = theme
        self._is_busy = is_busy
        self._size_file = folder / "window.json"
        self._window = None
        self._handle = 0
        self._size = SIZE
        self._place = (0, 0)
        self._maximized = False

    def run(self, url: str, has_page: Callable[[], bool]) -> bool:
        """Shows the window and returns when it is closed. Must run on the main thread.

        False if the page never appeared, which means a browser should be used.
        """
        import webview

        self._remember_size()
        dark = self._theme == "dark" or (self._theme == "system" and _windows_is_dark())
        webview.settings["ALLOW_DOWNLOADS"] = True
        port = os.environ.get("EXPLAIN_MY_MOVE_DEBUG_PORT", "")
        if port.isdigit():  # lets packaging/check_windows.py use the page
            webview.settings["REMOTE_DEBUGGING_PORT"] = int(port)
        self._window = webview.create_window(
            TITLE,
            url,
            width=self._size[0],
            height=self._size[1],
            x=self._place[0],
            y=self._place[1],
            min_size=SMALLEST,
            maximized=self._maximized,
            background_color=_BACKGROUND["dark" if dark else "light"],
            text_select=True,
            zoomable=True,
        )
        events = self._window.events
        events.shown += self._shown
        events.loaded += self._loaded
        events.closing += self._closing
        gave_up = threading.Event()

        def watch() -> None:
            end = time.monotonic() + PATIENCE
            while time.monotonic() < end:
                if has_page() or self._window is None:
                    return
                time.sleep(0.25)
            log.error("The window stayed empty. Using a browser instead.")
            gave_up.set()
            self._window.destroy()

        threading.Thread(target=watch, daemon=True).start()
        try:
            webview.start(
                gui="edgechromium", private_mode=False, storage_path=str(self._folder / "window")
            )
        except Exception:
            log.exception("The window could not be opened")
            gave_up.set()
        self._window = None
        self._handle = 0
        self._save_size()
        return not gave_up.is_set()

    def to_front(self) -> bool:
        if not self._handle:
            return False
        user32 = ctypes.windll.user32
        if user32.IsIconic(self._handle):
            user32.ShowWindow(self._handle, _SW_RESTORE)
        user32.SetForegroundWindow(self._handle)
        return True

    # Events

    def _shown(self) -> None:
        with contextlib.suppress(Exception):
            self._handle = self._window.native.Handle.ToInt32()

    def _loaded(self) -> None:
        """Turns the usual right-click menu on, so text can be pasted with the mouse.

        The page itself hides it everywhere it is of no use.
        """
        with contextlib.suppress(Exception):
            from System import Action  # part of .NET, there once the window is open

            view = self._window.native.webview

            def change() -> None:
                view.CoreWebView2.Settings.AreDefaultContextMenusEnabled = True

            view.Invoke(Action(change))

    def _closing(self) -> bool:
        """Runs on the window's own thread. False keeps the window open."""
        if self._is_busy() and not self._close_anyway():
            return False
        with contextlib.suppress(Exception):
            form = self._window.native
            state = int(form.WindowState)  # 0 normal, 1 minimized, 2 maximized
            box = form.RestoreBounds if state else form.Bounds
            scale = ctypes.windll.user32.GetDpiForWindow(self._handle) / 96
            self._size = (round(box.Width / scale), round(box.Height / scale))
            self._maximized = state == 2
        return True

    def _close_anyway(self) -> bool:
        answer = ctypes.windll.user32.MessageBoxW(
            self._handle,
            "A review is still running. If you close the app now, that game is not saved.\n\n"
            "Close anyway?",
            TITLE,
            _YES_NO | _WARNING | _SECOND_BUTTON,
        )
        return answer != _NO

    # Size

    def _remember_size(self) -> None:
        with contextlib.suppress(OSError, ValueError, TypeError, KeyError):
            saved = json.loads(self._size_file.read_text(encoding="utf-8"))
            self._size = (int(saved["width"]), int(saved["height"]))
            self._maximized = saved["maximized"] is True
        left, top, width, height = _room()
        self._size = fit(self._size, (width, height))
        # In the middle. pywebview would leave it to Windows, which may let it hang
        # over the edge of a small screen.
        self._place = (
            left + max(0, width - self._size[0]) // 2,
            top + max(0, height - self._size[1]) // 2,
        )

    def _save_size(self) -> None:
        width, height = self._size
        values = {"width": width, "height": height, "maximized": self._maximized}
        with contextlib.suppress(OSError):
            self._size_file.write_text(json.dumps(values), encoding="utf-8")


def fit(size: tuple[int, int], room: tuple[int, int]) -> tuple[int, int]:
    """The wanted size, but never larger than the screen or too small to use."""
    return tuple(max(low, min(want, most)) for want, low, most in zip(size, SMALLEST, room))


def _room() -> tuple[int, int, int, int]:
    """Left, top, width and height of the screen without the taskbar, in the units the page uses."""

    class Rect(ctypes.Structure):
        _fields_ = [(side, ctypes.c_long) for side in ("left", "top", "right", "bottom")]

    area = Rect()
    user32 = ctypes.windll.user32
    if not user32.SystemParametersInfoW(0x30, 0, ctypes.byref(area), 0):
        return 0, 0, *SIZE
    scale = (user32.GetDpiForSystem() or 96) / 96
    sides = (area.left, area.top, area.right - area.left, area.bottom - area.top)
    return tuple(int(side / scale) for side in sides)


def _windows_is_dark() -> bool:
    import winreg

    name = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
    with contextlib.suppress(OSError), winreg.OpenKey(winreg.HKEY_CURRENT_USER, name) as key:
        return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 0
    return False
