"""The window itself only exists on Windows. packaging/check_windows.py tries it there."""

import os

import pytest

from explain_my_move import window


def test_the_window_fits_the_screen_and_stays_usable():
    assert window.fit((1280, 860), (1920, 1040)) == (1280, 860)
    assert window.fit((1280, 860), (1024, 720)) == (1024, 720)
    assert window.fit((10, 10), (1920, 1040)) == window.SMALLEST


@pytest.mark.skipif(os.name == "nt", reason="Windows can show it")
def test_other_systems_use_a_browser():
    assert not window.available()
    window.prepare()
    window.let_others_come_to_the_front()
