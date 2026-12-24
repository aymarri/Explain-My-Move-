"""Fetches a player's recent public games from Lichess or Chess.com.

Both sites offer this without an account. Only the player name typed by the
user is sent, and only when they ask for it.
"""

from __future__ import annotations

import io
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable

import chess.pgn

from .openings import opening_name

SITES = ("lichess", "chess.com")
MAX_GAMES = 30  # in one import
MAX_LISTED = 300  # from one file or pasted text
_STANDARD = {"standard", "chess", "classical", "normal", "from position"}
_NAME = re.compile(r"[A-Za-z0-9_-]{2,40}")

Fetch = Callable[[str, str], bytes]


class ImportFailed(RuntimeError):
    """The games could not be fetched. The message is meant for the user."""


def recent_games(site: str, player: str, limit: int = 10, fetch: Fetch | None = None) -> list[dict]:
    """The player's latest standard games, newest first, each with its PGN."""
    player = player.strip()
    if not _NAME.fullmatch(player):
        raise ImportFailed("That does not look like a player name.")
    limit = max(1, min(MAX_GAMES, limit))
    fetch = fetch or _fetch
    if site == "lichess":
        text = _from_lichess(player, limit, fetch)
    elif site == "chess.com":
        text = _from_chess_com(player, limit, fetch)
    else:
        raise ImportFailed("Choose Lichess or Chess.com.")
    games = games_in(text, limit)
    if not games:
        raise ImportFailed(f"No standard games were found for {player}.")
    return games


def _from_lichess(player: str, limit: int, fetch: Fetch) -> str:
    query = urllib.parse.urlencode(
        {
            "max": limit,
            "perfType": "ultraBullet,bullet,blitz,rapid,classical,correspondence",
            "clocks": "false",
            "evals": "false",
            "opening": "true",
        }
    )
    url = f"https://lichess.org/api/games/user/{player}?{query}"
    return fetch(url, "application/x-chess-pgn").decode("utf-8", "replace")


def _from_chess_com(player: str, limit: int, fetch: Fetch) -> str:
    base = f"https://api.chess.com/pub/player/{player.lower()}/games/archives"
    months = json.loads(fetch(base, "application/json")).get("archives", [])
    texts: list[str] = []
    for month in reversed(months):
        # The list comes from the site, so make sure it still points there.
        if not month.startswith("https://api.chess.com/pub/player/"):
            continue
        games = json.loads(fetch(month, "application/json")).get("games", [])
        for game in sorted(games, key=lambda g: g.get("end_time", 0), reverse=True):
            if game.get("rules") == "chess" and game.get("pgn"):
                texts.append(game["pgn"])
                if len(texts) == limit:
                    return "\n\n".join(texts)
    return "\n\n".join(texts)


def games_in(text: str, limit: int = MAX_GAMES) -> list[dict]:
    """Every readable standard game in a PGN text, described so the user can pick one.

    A game with an illegal move is left out, because only its start could be read.
    """
    source = io.StringIO(text.strip())
    games = []
    while len(games) < limit:
        game = chess.pgn.read_game(source)
        if game is None:
            break
        variant = game.headers.get("Variant", "Standard").casefold()
        if not game.variations or game.errors or variant not in _STANDARD:
            continue
        headers = game.headers
        games.append(
            {
                "white": headers.get("White", "?"),
                "black": headers.get("Black", "?"),
                "result": headers.get("Result", "*"),
                "date": headers.get("UTCDate") or headers.get("Date", ""),
                "time_control": headers.get("TimeControl", ""),
                "opening": headers.get("Opening") or _opening(game),
                "moves": (game.end().ply() + 1) // 2,
                "pgn": str(game),
            }
        )
    return games


def _opening(game: chess.pgn.Game) -> str:
    """The last named opening in the first moves, for sites that do not send one."""
    board, name = game.board(), ""
    for number, move in enumerate(game.mainline_moves()):
        if number == 30:
            break
        board.push(move)
        found = opening_name(board)
        if found:
            name = found[1]
    return name


def _fetch(url: str, accept: str) -> bytes:
    request = urllib.request.Request(
        url, headers={"Accept": accept, "User-Agent": "explain-my-move"}
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as reply:
            return reply.read()
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise ImportFailed("No player with that name was found.") from error
        if error.code == 429:
            raise ImportFailed("The site is busy. Wait a minute and try again.") from error
        raise ImportFailed(f"The site answered with an error ({error.code}).") from error
    except (urllib.error.URLError, OSError) as error:
        raise ImportFailed("The site could not be reached. Check your connection.") from error
