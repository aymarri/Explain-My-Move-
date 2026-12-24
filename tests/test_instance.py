import subprocess
import sys
import threading

from werkzeug.serving import make_server

from explain_my_move.instance import Instance, tell
from explain_my_move.server import create_app
from tests.test_review import FOOLS_MATE
from tests.test_server import FakeEngines


def test_only_the_first_copy_gets_the_folder(tmp_path):
    first, second = Instance(tmp_path), Instance(tmp_path)
    assert first.claim() and not second.claim()
    first.release()
    assert second.claim()
    second.release()


def test_a_crash_does_not_leave_the_folder_locked(tmp_path):
    code = (
        "import os, sys; from pathlib import Path; from explain_my_move.instance import Instance; "
        "assert Instance(Path(sys.argv[1])).claim(); os._exit(1)"
    )
    subprocess.run([sys.executable, "-c", code, str(tmp_path)], check=False)
    mine = Instance(tmp_path)
    assert mine.claim()
    mine.release()


def test_a_second_start_finds_the_first_and_hands_over_the_game(tmp_path):
    first, second = Instance(tmp_path), Instance(tmp_path)
    assert first.claim()
    assert second.other(patience=0) is None  # still starting
    app = create_app(tmp_path, engines=FakeEngines())
    server = make_server("127.0.0.1", 0, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    first.announce(f"http://127.0.0.1:{server.server_port}/")
    url = second.other(patience=2)
    assert url and tell(url, FOOLS_MATE) is False  # there is no window in this test
    assert app.extensions["explain_my_move"]["inbox"].take() == FOOLS_MATE
    server.shutdown()
    assert second.other(patience=0) is None  # it has stopped answering
    first.release()
