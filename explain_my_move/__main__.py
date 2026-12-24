"""Starts the app, or reviews a game straight from the command line."""

from __future__ import annotations

import argparse
import contextlib
import logging
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from logging.handlers import RotatingFileHandler
from pathlib import Path

import chess

from . import __version__, window
from .annotate import annotated_pgn
from .engine import DEPTHS, EngineMissing, EnginePool, find_stockfish
from .imports import decode
from .install import InstallError, install_stockfish
from .instance import Instance, tell
from .review import BadGame, GameReview, judge_move, read_game, read_position, review_game
from .settings import Settings, data_folder

PORT = 8421
CLOSE_AFTER = 20  # seconds without an open page


class Trouble(RuntimeError):
    """The app cannot start. The message is meant for the user."""


def main(arguments: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if arguments is None else arguments
    # Opening a PGN file with the app gives its path and nothing else.
    if len(arguments) == 1 and Path(arguments[0]).is_file():
        arguments = ["app", arguments[0]]
    args = _parser().parse_args(arguments)
    try:
        return args.run(args)
    except Trouble as error:
        print(f"Error: {error}", file=sys.stderr)
        _show_error(str(error))
        return 1
    except (BadGame, EngineMissing, InstallError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="explain-my-move", description="Explains why chess moves are good or bad."
    )
    parser.add_argument("--version", action="version", version=__version__)
    parser.set_defaults(
        run=_open_app, file=None, port=PORT, browser=False, no_browser=False, stay=False
    )
    commands = parser.add_subparsers(title="commands", metavar="")

    app = commands.add_parser("app", help="open the app (this is the default)")
    app.add_argument("file", type=Path, nargs="?", help="a PGN file to open")
    app.add_argument("--port", type=int, default=PORT)
    app.add_argument("--browser", action="store_true", help="use a browser, not a window")
    app.add_argument("--no-browser", action="store_true", help="do not open a window")
    app.add_argument("--stay", action="store_true", help="keep running when the page is closed")
    app.set_defaults(run=_open_app)

    review = commands.add_parser("review", help="review a game from a PGN file")
    review.add_argument("pgn", type=Path)
    review.add_argument("--out", type=Path, help="also save the annotated game here")
    _add_choices(review)
    review.set_defaults(run=_review)

    move = commands.add_parser("move", help="explain one move in one position")
    move.add_argument("fen", help='the position, or "start"')
    move.add_argument("move", help="for example Nf3 or g1f3")
    _add_choices(move)
    move.set_defaults(run=_move)

    install = commands.add_parser("install-engine", help="download Stockfish")
    install.set_defaults(run=_install)
    return parser


def _add_choices(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--depth", choices=DEPTHS, default="standard")
    parser.add_argument("--level", choices=("beginner", "intermediate"), default="beginner")


# The app


def _open_app(args: argparse.Namespace) -> int:
    try:
        folder = data_folder()
        _log_problems(folder / "app.log")
        return _run_app(args, folder)
    except Trouble:
        raise
    except Exception as error:
        logging.getLogger(__name__).exception("The app could not start")
        raise Trouble(f"Explain My Move could not start.\n\n{error}") from error


def _run_app(args: argparse.Namespace, folder: Path) -> int:
    pgn = _read(args.file) if args.file else ""
    if _is_packaged():
        # Otherwise the folder the app was started in cannot be moved or deleted.
        os.chdir(folder)
    window.prepare()
    instance = Instance(folder)
    if not instance.claim():
        return _use_running_copy(instance, args, pgn)

    from werkzeug.serving import make_server

    from .server import create_app

    app = create_app(folder)
    port = args.port if _is_free(args.port) else 0
    server = make_server("127.0.0.1", port, app, threaded=True)
    url = f"http://127.0.0.1:{server.server_port}/"
    parts = app.extensions["explain_my_move"]
    if pgn:
        parts["inbox"].put(pgn)
    instance.announce(url)
    try:
        if args.browser or args.no_browser or args.stay or not window.available():
            _serve_browser(args, server, url, parts)
        else:
            _serve_window(args, server, url, parts, folder)
    except KeyboardInterrupt:
        pass
    finally:
        instance.release()
        parts["engines"].close()
        parts["library"].close()
    return 0


def _use_running_copy(instance: Instance, args: argparse.Namespace, pgn: str) -> int:
    print("Explain My Move is already running.")
    window.let_others_come_to_the_front()
    url = instance.other()
    if url is None:
        raise Trouble(
            "Explain My Move is already running but does not answer. Close it in Task Manager, "
            "or restart the computer, and try again."
        )
    if not tell(url, pgn) and not args.no_browser:
        _show(url)
    return 0


def _serve_window(args, server, url: str, parts: dict, folder: Path) -> None:
    visitors, jobs = parts["visitors"], parts["jobs"]
    app_window = window.AppWindow(folder, parts["settings"]["theme"], lambda: bool(jobs.active()))
    parts["show"] = app_window.to_front
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    worked = app_window.run(url, lambda: visitors.any_yet)
    parts["show"] = lambda: False
    server.shutdown()
    thread.join(5)
    if not worked:
        _serve_browser(args, server, url, parts)


def _serve_browser(args, server, url: str, parts: dict) -> None:
    print(f"Explain My Move is running at {url}")
    print("Close the page or press Ctrl+C to stop." if not args.stay else "Press Ctrl+C to stop.")
    if not args.stay:
        threading.Thread(target=_stop_when_unused, args=(server, parts), daemon=True).start()
    if not args.no_browser:
        threading.Timer(0.3, _show, (url,)).start()
    server.serve_forever()


def _read(file: Path) -> str:
    try:
        return decode(file.read_bytes())
    except OSError as error:
        raise Trouble(f"Could not open {file}: {error.strerror}") from error


def _is_packaged() -> bool:
    return bool(getattr(sys, "frozen", False))


def _show_error(text: str) -> None:
    # Started from a terminal, the message is already there.
    if _is_packaged() or sys.stderr is None:
        with contextlib.suppress(Exception):
            window.show_error(text)


def _log_problems(file: Path) -> None:
    """The packaged app has no terminal, so problems are written to a small file."""
    handler = RotatingFileHandler(file, maxBytes=200_000, backupCount=1, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.WARNING, handlers=[handler])
    logging.getLogger("werkzeug").setLevel(logging.ERROR)


def _is_free(port: int) -> bool:
    with socket.socket() as test:
        if os.name != "nt":
            # Right after the app is closed, its port still counts as used for a
            # minute. On Windows this option would mean something else: sharing.
            test.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            test.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def _stop_when_unused(server, parts: dict) -> None:
    """Closes the app once its last page is gone and no review is running."""
    visitors, jobs = parts["visitors"], parts["jobs"]
    while True:
        time.sleep(2)
        if visitors.any_yet and visitors.gone_for() > CLOSE_AFTER and not jobs.active():
            server.shutdown()
            return


def _show(url: str) -> None:
    """Opens the app in its own window where Edge or Chrome allows it, else in a tab."""
    for browser in _app_browsers():
        try:
            subprocess.Popen(
                [browser, f"--app={url}", "--window-size=1280,860"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return
        except OSError:
            continue
    webbrowser.open(url)


def _app_browsers() -> list[str]:
    if os.name == "nt":
        roots = [os.environ.get(n) for n in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
        places = ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe")
        paths = [Path(root) / place for place in places for root in roots if root]
        return [str(path) for path in paths if path.is_file()]
    if sys.platform == "darwin":
        return []  # macOS opens a normal tab, which is what users there expect
    names = ("google-chrome", "chromium", "chromium-browser", "microsoft-edge")
    return [path for name in names if (path := shutil.which(name))]


# Commands


def _pool() -> EnginePool:
    folder = data_folder()
    path = find_stockfish(Settings(folder)["engine_path"], folder / "stockfish")
    if path is None:
        raise EngineMissing("Stockfish was not found. Run: explain-my-move install-engine")
    return EnginePool(path)


def _review(args: argparse.Namespace) -> int:
    game = read_game(_read(args.pgn))
    pool = _pool()
    result = GameReview(dict(game.headers), game.board().fen())
    try:
        for move in review_game(game, lambda boards: pool.analyse_all(boards, args.depth)):
            result.moves.append(move)
            _print_move(move, args.level, only_weak=True)
    finally:
        pool.close()
    summary = result.summary()
    print()
    for side in ("white", "black"):
        name = game.headers.get(side.title(), "?")
        print(f"{side.title():6}{name}: accuracy {summary[side]['accuracy']}")
    print(summary["story"])
    if args.out:
        args.out.write_text(annotated_pgn(game, result.to_dict(), args.level), encoding="utf-8")
        print(f"Saved the annotated game to {args.out}")
    return 0


def _move(args: argparse.Namespace) -> int:
    before = read_position("" if args.fen == "start" else args.fen)
    try:
        move = before.parse_san(args.move)
    except ValueError:
        try:
            move = before.parse_uci(args.move)
        except ValueError:
            raise BadGame(f"{args.move} is not a legal move in that position.") from None
    if not move:
        raise BadGame(f"{args.move} is not a legal move in that position.")
    after = before.copy()
    after.push(move)
    pool = _pool()
    try:
        best, played = pool.analyse_all([before, after], args.depth)
    finally:
        pool.close()
    _print_move(judge_move(before, move, best, played), args.level)
    return 0


def _print_move(move, level: str, only_weak: bool = False) -> None:
    if only_weak and not move.grade.is_bad and not move.grade.symbol:
        return
    dots = "." if move.color == chess.WHITE else "..."
    print(f"\n{move.number}{dots}{move.san}{move.grade.symbol}  {move.grade.value}")
    print(f"  {move.score.describe()} ({move.score.text()}).")
    for point in move.explanation.points:
        print(f"  - {getattr(point, level)}")
    if move.explanation.better_move:
        print(f"  Better: {move.explanation.better_move}")
        for point in move.explanation.better_points:
            print(f"  - {getattr(point, level)}")


def _install(args: argparse.Namespace) -> int:
    shown = 0

    def progress(done: int, total: int) -> None:
        nonlocal shown
        percent = 100 * done // total if total else 0
        if percent >= shown + 10:
            shown = percent - percent % 10
            print(f"  {shown}%")

    print("Downloading Stockfish...")
    path = install_stockfish(data_folder() / "stockfish", progress)
    print(f"Stockfish is ready: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
