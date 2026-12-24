"""Reads games from PGN text and fetches public games from Lichess and Chess.com.

Both sites offer this without an account. Only the player name or game link typed
by the user is sent, and only when they ask for it.
"""

from __future__ import annotations

import io
import json
import re
import urllib.error
import urllib.parse
from collections.abc import Callable

import chess.pgn

from .internet import open_url
from .library import game_key
from .openings import opening_name

SITES = ("lichess", "chess.com")
MAX_GAMES = 30  # in one import
MAX_LISTED = 300  # from one file or pasted text
_STANDARD = {"standard", "chess", "classical", "normal", "from position"}
_NAME = re.compile(r"[A-Za-z0-9_-]{2,40}")
_LINK = re.compile(r"(?:https?://)?(?:www\.)?(lichess\.org|chess\.com)/(\S*)", re.IGNORECASE)
# Lichess pages whose address looks like that of a game.
_NOT_GAMES = {"training", "practice", "analysis", "timeline", "features", "streamer"}

Fetch = Callable[[str, str], bytes]


class ImportFailed(RuntimeError):
    """The games could not be fetched. The message is meant for the user."""


class NotFound(ImportFailed):
    """The site does not know this player or game."""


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
            "clocks": "true",
            "evals": "false",
            "opening": "true",
        }
    )
    url = f"https://lichess.org/api/games/user/{player}?{query}"
    return fetch(url, "application/x-chess-pgn").decode("utf-8", "replace")


def _from_chess_com(player: str, limit: int, fetch: Fetch) -> str:
    base = f"https://api.chess.com/pub/player/{player.lower()}/games/archives"
    months = _json(fetch(base, "application/json")).get("archives", [])
    texts: list[str] = []
    for month in reversed(months):
        # The list comes from the site, so make sure it still points there.
        if not month.startswith("https://api.chess.com/pub/player/"):
            continue
        games = _json(fetch(month, "application/json")).get("games", [])
        for game in sorted(games, key=lambda g: g.get("end_time", 0), reverse=True):
            if game.get("rules") == "chess" and game.get("pgn"):
                texts.append(game["pgn"])
                if len(texts) == limit:
                    return "\n\n".join(texts)
    return "\n\n".join(texts)


def _json(data: bytes) -> dict:
    try:
        answer = json.loads(data)
    except ValueError:
        answer = None
    if not isinstance(answer, dict):
        raise ImportFailed("The site sent an answer that could not be read. Try again later.")
    return answer


def is_link(text: str) -> bool:
    """Whether the text is nothing but a link to Lichess or Chess.com."""
    return bool(_LINK.fullmatch(text.strip()))


def game_from_link(link: str, fetch: Fetch | None = None) -> str:
    """The PGN of the Lichess game a link points to."""
    site, path = _LINK.fullmatch(link.strip()).groups()
    if site.casefold() == "chess.com":
        raise ImportFailed(
            "Chess.com does not give out single games by link. Enter your player name under "
            "Get your recent games, or paste the PGN from the game's Share button."
        )
    # Eight characters name the game. Four more are added in a player's own link.
    match = re.match(r"([A-Za-z0-9]{8})(?:[A-Za-z0-9]{4})?(?![A-Za-z0-9])", path)
    if not match or match[1].casefold() in _NOT_GAMES:
        raise ImportFailed("That link does not lead to a Lichess game.")
    url = f"https://lichess.org/game/export/{match[1]}?clocks=true&evals=false&opening=true"
    try:
        data = (fetch or _fetch)(url, "application/x-chess-pgn")
    except NotFound:
        raise NotFound("Lichess does not know that game.") from None
    return data.decode("utf-8", "replace")


def decode(data: bytes) -> str:
    """Text from a PGN file. Older programs save names like Müller in the Windows encoding."""
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace")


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
                "key": game_key(
                    headers, game.board().fen(), [m.uci() for m in game.mainline_moves()]
                ),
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
    try:
        with open_url(url, accept) as reply:
            return reply.read()
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise NotFound("No player with that name was found.") from error
        if error.code == 429:
            raise ImportFailed("The site is busy. Wait a minute and try again.") from error
        raise ImportFailed(f"The site answered with an error ({error.code}).") from error
    except (urllib.error.URLError, OSError) as error:
        raise ImportFailed("The site could not be reached. Check your connection.") from error
