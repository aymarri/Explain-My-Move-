"""Finding, starting and resting Stockfish, without needing the real one."""

import concurrent.futures

import chess
import chess.engine
import pytest

from explain_my_move import engine as engine_module
from explain_my_move.engine import Engine, EngineMissing, EnginePool, find_stockfish


class FakeProcess:
    """Stands in for a running Stockfish."""

    started = []

    def __init__(self, path, **options):
        self.path, self.options = path, options
        self.id = {"name": "Fake 1"}
        self.closed = False
        self.answers = [{"score": chess.engine.PovScore(chess.engine.Cp(20), chess.WHITE)}]
        self.answers[0]["pv"] = [chess.Move.from_uci("e2e4")]
        FakeProcess.started.append(self)

    def configure(self, options):
        pass

    def analyse(self, board, limit, **options):
        return self.answers

    def close(self):
        self.closed = True


@pytest.fixture(autouse=True)
def fake(monkeypatch):
    FakeProcess.started = []
    monkeypatch.setattr(
        chess.engine.SimpleEngine, "popen_uci", lambda path, **options: FakeProcess(path, **options)
    )


def test_stockfish_opens_no_terminal_on_windows(monkeypatch):
    # The app has no terminal of its own, so Windows gives every program it starts
    # a new one unless told not to. Eight engines meant eight black windows.
    monkeypatch.setattr(engine_module, "_ON_WINDOWS", True)
    Engine("stockfish.exe").analyse(chess.Board())
    create_no_window = 0x08000000
    assert FakeProcess.started[0].options["creationflags"] & create_no_window


def test_other_systems_get_no_windows_options(monkeypatch):
    monkeypatch.setattr(engine_module, "_ON_WINDOWS", False)
    Engine("stockfish").analyse(chess.Board())
    assert "creationflags" not in FakeProcess.started[0].options


def test_an_engine_that_says_nothing_is_an_error_not_a_crash():
    engine = Engine("stockfish")
    engine.analyse(chess.Board())
    FakeProcess.started[0].answers = [{}]
    with pytest.raises(EngineMissing):
        engine.analyse(chess.Board())


def test_resting_closes_the_engines_and_the_next_question_starts_them_again():
    pool = EnginePool("stockfish", 2)
    pool.analyse(chess.Board())
    pool.rest()
    assert all(process.closed for process in FakeProcess.started)
    assert pool.analyse(chess.Board())[0].score.cp == 20
    assert len(FakeProcess.started) == 2
    pool.close()


def test_resting_waits_for_an_engine_that_is_busy():
    pool = EnginePool("stockfish", 1)
    with concurrent.futures.ThreadPoolExecutor(4) as people:
        questions = [people.submit(pool.analyse, chess.Board()) for _ in range(20)]
        for _ in range(5):
            pool.rest()
        assert all(q.result(timeout=5)[0].score.cp == 20 for q in questions)
    pool.close()


def program(folder, name="stockfish"):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (name + (".exe" if engine_module._ON_WINDOWS else ""))
    path.write_text("")
    path.chmod(0o755)
    return path


def test_the_copy_that_comes_with_the_app_is_found(tmp_path, monkeypatch):
    monkeypatch.delenv("STOCKFISH_PATH", raising=False)
    bundled = program(tmp_path / "app" / "stockfish")
    monkeypatch.setattr(engine_module, "BUNDLED", tmp_path / "app" / "stockfish")
    assert find_stockfish(folder=tmp_path / "none") == str(bundled)
    # A copy downloaded by an older version does not hold the newer one back.
    program(tmp_path / "data" / "stockfish")
    assert find_stockfish(folder=tmp_path / "data") == str(bundled)


def test_the_installed_app_never_runs_an_engine_lying_next_to_a_game(tmp_path, monkeypatch):
    # Opening a .pgn file from a folder starts the app in that folder. A program
    # called stockfish.exe in there must not be run.
    monkeypatch.delenv("STOCKFISH_PATH", raising=False)
    monkeypatch.setattr(engine_module.shutil, "which", lambda name: None)
    planted = program(tmp_path / "stockfish")
    monkeypatch.chdir(tmp_path)
    assert find_stockfish() == str(planted)  # handy when working on the code
    monkeypatch.setattr(engine_module.sys, "frozen", True, raising=False)
    assert find_stockfish() != str(planted)
