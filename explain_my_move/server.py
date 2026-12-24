"""The local web server behind the interface.

It only listens on this computer. Other websites open in the same browser must
not be able to use it either, so every request is checked in `_guard`.
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

import chess
from flask import Flask, Response, abort, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException

from . import __version__
from .annotate import annotated_pgn
from .engine import EngineMissing, EnginePool, find_stockfish
from .explain import Line
from .imports import MAX_LISTED, ImportFailed, games_in, recent_games
from .install import InstallError, install_stockfish
from .jobs import Job, Jobs
from .library import Library
from .review import (
    BadGame,
    GameReview,
    ideas_for,
    judge_move,
    read_game,
    read_position,
    review_game,
)
from .settings import Settings, data_folder

WEB = Path(__file__).parent / "web"
MAX_PLIES = 800
_LOCAL = {"127.0.0.1", "localhost", "[::1]"}


class Engines:
    """Starts Stockfish when it is first needed and restarts it if the path changes."""

    def __init__(self, settings: Settings, folder: Path):
        self._settings = settings
        self._folder = folder
        self._lock = threading.Lock()
        self._pools: dict[str, EnginePool] = {}
        self._seen: OrderedDict[tuple[str, str], list[Line]] = OrderedDict()

    def path(self) -> str | None:
        return find_stockfish(self._settings["engine_path"], self._folder)

    def _pool(self, use: str, size: int | None) -> EnginePool:
        path = self.path()
        if path is None:
            raise EngineMissing("Stockfish is not installed yet.")
        with self._lock:
            pool = self._pools.get(use)
            if pool is None or pool.path != path:
                if pool:
                    pool.close()
                pool = self._pools[use] = EnginePool(path, size)
                self._seen.clear()
            return pool

    def for_reviews(self) -> EnginePool:
        return self._pool("reviews", None)

    def look(self, boards: list[chess.Board], depth: str) -> list[list[Line]]:
        """Searches positions the user is exploring.

        These have their own engines, so a running review does not hold them up.
        Recent answers are kept, because players go back and forth a lot.
        """
        pool = self._pool("exploring", 2)
        keys = [(board.fen(), depth) for board in boards]
        missing = [i for i, key in enumerate(keys) if key not in self._seen]
        found = dict(zip(missing, pool.analyse_all([boards[i] for i in missing], depth)))
        with self._lock:
            answers = [
                found[i] if i in found else self._seen.get(key) for i, key in enumerate(keys)
            ]
            for key, lines in zip(keys, answers):
                if lines is not None:
                    self._seen[key] = lines
                    self._seen.move_to_end(key)
            while len(self._seen) > 300:
                self._seen.popitem(last=False)
        # Another request may have dropped an answer in between. Ask again if so.
        return [a if a is not None else pool.analyse(b, depth) for a, b in zip(answers, boards)]

    def close(self) -> None:
        with self._lock:
            for pool in self._pools.values():
                pool.close()
            self._pools.clear()


class Visitors:
    """Counts open pages, so the app can close itself after the last one is gone."""

    def __init__(self):
        self._lock = threading.Lock()
        self._open = 0
        self._last_left = time.monotonic()
        self.any_yet = False

    def __enter__(self):
        with self._lock:
            self._open += 1
            self.any_yet = True

    def __exit__(self, *_):
        with self._lock:
            self._open -= 1
            self._last_left = time.monotonic()

    def gone_for(self) -> float:
        """Seconds since the last page was closed, or 0 while one is open."""
        with self._lock:
            return 0.0 if self._open else time.monotonic() - self._last_left


def create_app(
    folder: Path | None = None,
    import_games: Callable[..., list[dict]] = recent_games,
    engines: Engines | None = None,
) -> Flask:
    """Builds the web app. The arguments let the tests swap parts out."""
    folder = folder or data_folder()
    settings = Settings(folder)
    engines = engines or Engines(settings, folder / "stockfish")
    library = Library(folder / "library.db")
    jobs = Jobs((BadGame, EngineMissing, InstallError))
    visitors = Visitors()

    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = 4 * 1024 * 1024
    app.json.sort_keys = False
    app.extensions["explain_my_move"] = {
        "engines": engines,
        "library": library,
        "jobs": jobs,
        "visitors": visitors,
    }

    @app.before_request
    def _guard():
        # A site that points its own name at 127.0.0.1 still sends that name here.
        host = request.host.rsplit(":", 1)[0] if not request.host.endswith("]") else request.host
        if host not in _LOCAL:
            abort(403, "This app only answers requests from this computer.")
        origin = request.headers.get("Origin")
        if origin and urlsplit(origin).netloc != request.host:
            abort(403, "Requests from other websites are not allowed.")
        # Browsers cannot send JSON to another site without asking first, and
        # this server never says yes.
        if request.method in ("POST", "PATCH", "DELETE") and not request.is_json:
            abort(415, "Send JSON.")

    @app.after_request
    def _headers(response: Response) -> Response:
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
            "frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers.setdefault("Cache-Control", "no-cache")
        return response

    # Errors always come back as {"error": "a sentence for the user"}.

    @app.errorhandler(HTTPException)
    def _http_error(error: HTTPException):
        return jsonify(error=error.description), error.code

    @app.errorhandler(BadGame)
    def _bad_game(error: BadGame):
        return jsonify(error=str(error)), 400

    @app.errorhandler(ImportFailed)
    def _import_failed(error: ImportFailed):
        return jsonify(error=str(error)), 502

    @app.errorhandler(EngineMissing)
    def _engine_missing(error: EngineMissing):
        return jsonify(error=str(error), engine_missing=True), 503

    # Pages

    @app.get("/")
    def index():
        return send_from_directory(WEB, "index.html")

    @app.get("/web/<path:name>")
    def web_file(name: str):
        return send_from_directory(WEB, name)

    @app.get("/api/alive")
    def alive():
        """Stays open for as long as the page does. See `Visitors`."""

        def beat():
            with visitors:
                while True:
                    yield ": here\n\n"
                    time.sleep(5)

        return Response(beat(), mimetype="text/event-stream")

    @app.get("/api/state")
    def state():
        path = engines.path()
        return jsonify(
            app="explain-my-move",
            version=__version__,
            settings=settings.to_dict(),
            engine={"ready": path is not None, "path": path},
            practice=library.practice_counts(),
            jobs=[job.to_dict(start=len(job.items)) for job in jobs.active()],
        )

    @app.post("/api/settings")
    def change_settings():
        changes = _body()
        path = changes.get("engine_path")
        if path and not Path(str(path)).is_file():
            abort(400, "There is no file at that path.")
        try:
            settings.update(changes)
        except ValueError as error:
            abort(400, str(error))
        if "names" in changes:
            library.recognise(settings.side_of)
        return state()

    # Engine

    @app.post("/api/engine/install")
    def install():
        def work(job: Job) -> dict:
            path = install_stockfish(folder / "stockfish", job.step)
            engines.close()
            return {"path": str(path)}

        return jsonify(jobs.start("Installing Stockfish", work).to_dict())

    # Reviews

    @app.post("/api/read")
    def read():
        """Lists the games in a PGN text so the user can pick one."""
        games = games_in(_text("pgn"), MAX_LISTED + 1)
        if not games:
            read_game(_text("pgn"))  # explains what is wrong with the text
        return jsonify(games=games[:MAX_LISTED], more=len(games) > MAX_LISTED)

    @app.post("/api/review")
    def review():
        body = _body()
        game = read_game(_text("pgn"))
        moves = list(game.mainline_moves())
        if len(moves) > MAX_PLIES:
            abort(400, f"Games longer than {MAX_PLIES // 2} moves are not supported.")
        if engines.path() is None:
            raise EngineMissing("Stockfish is not installed yet.")
        depth = _choice(body, "depth", ("quick", "standard", "deep"), settings["depth"])
        headers = dict(game.headers)
        white, black = headers.get("White", "?"), headers.get("Black", "?")
        side = _choice(body, "side", ("white", "black"), settings.side_of(white, black))

        def work(job: Job) -> dict:
            pool = engines.for_reviews()
            result = GameReview(headers, game.board().fen())
            job.step(0, len(moves))
            steps = review_game(game, lambda boards: pool.analyse_all(boards, depth))
            for move in steps:
                result.moves.append(move)
                job.step(len(result.moves), len(moves), move.to_dict())
            saved = result.to_dict()
            game_id = library.save(str(game), saved, depth, pool.name, side)
            return {"game_id": game_id, "summary": saved["summary"]}

        job = jobs.start(f"{white} vs {black}", work)
        return jsonify(job=job.to_dict(), game=_outline(game), side=side)

    @app.get("/api/jobs/<int:job_id>")
    def job_progress(job_id: int):
        job = jobs.get(job_id) or abort(404, "That job is no longer known.")
        return jsonify(job.to_dict(request.args.get("start", 0, int)))

    @app.delete("/api/jobs/<int:job_id>")
    def cancel_job(job_id: int):
        return jsonify(cancelled=jobs.cancel(job_id))

    @app.post("/api/import")
    def import_from_site():
        body = _body()
        limit = body.get("limit", 10)
        if not isinstance(limit, int):
            abort(400, "The number of games must be a whole number.")
        return jsonify(games=import_games(_text("site"), _text("player"), limit))

    # Library

    @app.get("/api/games")
    def all_games():
        return jsonify(games=library.games())

    @app.get("/api/games/<int:game_id>")
    def one_game(game_id: int):
        return jsonify(_game(game_id))

    @app.patch("/api/games/<int:game_id>")
    def change_game(game_id: int):
        side = _body().get("side")
        if side not in ("white", "black", None):
            abort(400, "Choose White or Black.")
        if not library.set_side(game_id, side):
            abort(404, "That game is not in your library.")
        return jsonify(ok=True)

    @app.delete("/api/games/<int:game_id>")
    def delete_game(game_id: int):
        if not library.delete(game_id):
            abort(404, "That game is not in your library.")
        return jsonify(ok=True)

    @app.get("/api/games/<int:game_id>/pgn")
    def export(game_id: int):
        saved = _game(game_id)
        text = annotated_pgn(read_game(saved["pgn"]), saved["review"], settings["level"])
        return Response(
            text,
            mimetype="application/x-chess-pgn",
            headers={"Content-Disposition": f'attachment; filename="reviewed-game-{game_id}.pgn"'},
        )

    @app.get("/api/insights")
    def insights():
        return jsonify(library.insights())

    # The board

    @app.get("/api/legal")
    def legal():
        """Where every piece can go, so the page needs no chess rules of its own."""
        board = read_position(request.args.get("fen", ""))
        targets: dict[str, list[str]] = {}
        for move in board.legal_moves:
            squares = targets.setdefault(chess.square_name(move.from_square), [])
            name = chess.square_name(move.to_square)
            if name not in squares:
                squares.append(name)
        return jsonify(
            fen=board.fen(),
            turn="white" if board.turn else "black",
            targets=targets,
            check=chess.square_name(board.king(board.turn)) if board.is_check() else None,
        )

    @app.post("/api/move")
    def try_move():
        """Grades and explains any legal move in any position."""
        body = _body()
        before = read_position(_text("fen"))
        return jsonify(_judge(before, _move(before, body)).to_dict())

    @app.post("/api/line")
    def line():
        """Turns moves in notation into positions, so a line can be played through."""
        board = read_position(_text("fen"))
        names = _body().get("moves")
        if not isinstance(names, list) or len(names) > 40:
            abort(400, "The line could not be read.")
        steps = []
        for name in names:
            number, color = board.fullmove_number, "white" if board.turn else "black"
            move = _move(board, {"move": name})
            san = board.san_and_push(move)
            steps.append(
                {
                    "number": number,
                    "color": color,
                    "san": san,
                    "uci": move.uci(),
                    "fen_after": board.fen(),
                }
            )
        return jsonify(moves=steps)

    @app.post("/api/ideas")
    def ideas():
        """The engine's three best moves, each with its reasons."""
        board = read_position(_text("fen"))
        lines = engines.look([board], settings["depth"])[0]
        return jsonify(
            turn="white" if board.turn else "black",
            score=lines[0].score.to_dict(),
            ideas=ideas_for(board, lines),
        )

    # Practice

    @app.get("/api/practice")
    def practice():
        return jsonify(counts=library.practice_counts(), item=library.next_practice())

    @app.post("/api/practice")
    def answer():
        body = _body()
        game_id, ply = body.get("game_id"), body.get("ply")
        saved = _game(game_id) if isinstance(game_id, int) else abort(400, "Which game?")
        moves = saved["review"]["moves"]
        original = next((m for m in moves if m["ply"] == ply), None)
        if original is None:
            abort(404, "That position is not in the game.")
        before = read_position(original["fen_before"])
        judged = _judge(before, _move(before, body))
        solved = not judged.grade.is_bad and judged.uci != original["uci"]
        plan = None
        if body.get("first", True):
            plan = library.practised(game_id, ply, solved)
        return jsonify(
            solved=solved, move=judged.to_dict(), plan=plan, counts=library.practice_counts()
        )

    # Shared by the routes above

    def _judge(before: chess.Board, move: chess.Move):
        after = before.copy()
        after.push(move)
        best, played = engines.look([before, after], settings["depth"])
        return judge_move(before, move, best, played)

    def _game(game_id: int) -> dict:
        return library.game(game_id) or abort(404, "That game is not in your library.")

    return app


def _body() -> dict:
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        abort(400, "The request could not be read.")
    return body


def _text(name: str) -> str:
    value = _body().get(name, "")
    if not isinstance(value, str):
        abort(400, f"{name} must be text.")
    return value


def _choice(body: dict, name: str, allowed: tuple[str, ...], default):
    value = body.get(name) or default
    if value is not None and value not in allowed:
        abort(400, f"{name} must be one of: {', '.join(allowed)}.")
    return value


def _move(board: chess.Board, body: dict) -> chess.Move:
    text = body.get("move")
    try:
        move = chess.Move.from_uci(str(text))
    except ValueError:
        try:
            move = board.parse_san(str(text))
        except ValueError:
            abort(400, "That is not a move.")
    if move not in board.legal_moves:
        abort(400, "That move is not legal here.")
    return move


def _outline(game) -> dict:
    """The game without a review, so the page can show it while it waits."""
    board = game.board()
    start = board.fen()
    moves = []
    for move in game.mainline_moves():
        entry = {
            "ply": len(moves) + 1,
            "number": board.fullmove_number,
            "color": "white" if board.turn else "black",
            "uci": move.uci(),
            "fen_before": board.fen(),
        }
        entry["san"] = board.san(move)
        board.push(move)
        entry["fen_after"] = board.fen()
        moves.append(entry)
    return {"headers": dict(game.headers), "start_fen": start, "moves": moves}
