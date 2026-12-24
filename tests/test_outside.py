"""Everything that comes from the internet: imported games and the engine download."""

import hashlib
import io
import json
import tarfile
import urllib.parse
import zipfile

import pytest

from explain_my_move.engine import find_stockfish
from explain_my_move.imports import (
    ImportFailed,
    decode,
    game_from_link,
    games_in,
    is_link,
    recent_games,
)
from explain_my_move.install import InstallError, file_for_this_computer, unpack
from explain_my_move.updates import newer_version

GAME = '[White "{white}"]\n[Black "{black}"]\n[Result "1-0"]\n[UTCDate "2026.01.02"]\n\n1. e4 e5 2. Qh5 Ke7 3. Qxe5# 1-0'


def test_lichess_games():
    asked = []

    def fetch(url, accept):
        asked.append(url)
        return "\n\n\n".join(GAME.format(white=w, black="me") for w in "ab").encode()

    games = recent_games("lichess", " me ", 2, fetch)
    assert [g["white"] for g in games] == ["a", "b"]
    assert games[0]["moves"] == 3 and games[0]["date"] == "2026.01.02"
    url = urllib.parse.urlsplit(asked[0])
    assert url.netloc == "lichess.org" and url.path == "/api/games/user/me"
    assert urllib.parse.parse_qs(url.query)["max"] == ["2"]


def test_chess_com_games_newest_first_without_variants():
    base = "https://api.chess.com/pub/player/me/games/"
    pages = {
        base + "archives": {
            "archives": [base + "2025/12", "https://evil.example/x", base + "2026/01"]
        },
        base + "2026/01": {
            "games": [
                {"rules": "chess", "end_time": 1, "pgn": GAME.format(white="older", black="me")},
                {
                    "rules": "chess960",
                    "end_time": 3,
                    "pgn": GAME.format(white="variant", black="me"),
                },
                {"rules": "chess", "end_time": 2, "pgn": GAME.format(white="newer", black="me")},
            ]
        },
        base + "2025/12": {
            "games": [
                {"rules": "chess", "end_time": 0, "pgn": GAME.format(white="oldest", black="me")}
            ]
        },
    }
    games = recent_games("chess.com", "Me", 3, lambda url, accept: json.dumps(pages[url]).encode())
    assert [g["white"] for g in games] == ["newer", "older", "oldest"]
    # Chess.com does not name the opening, so the app does.
    assert games[0]["opening"] == "King's Pawn Game: Wayward Queen Attack"


@pytest.mark.parametrize("site", ["lichess", "chess.com"])
def test_an_answer_that_makes_no_sense_gets_a_message(site):
    with pytest.raises(ImportFailed):
        recent_games(site, "me", 3, lambda url, accept: b"<html>Just a moment...</html>")


@pytest.mark.parametrize("name", ["", "a", "../admin", "me?max=9", "x" * 60, "two words"])
def test_player_names_are_checked_before_asking(name):
    def fetch(url, accept):
        raise AssertionError("must not be called")

    with pytest.raises(ImportFailed):
        recent_games("lichess", name, 5, fetch)


def test_files_with_several_games():
    text = "\n\n".join(GAME.format(white=w, black="x") for w in "abc")
    assert [g["white"] for g in games_in(text)] == ["a", "b", "c"]
    assert games_in("nothing here") == []


def test_only_games_that_can_be_read_to_the_end_are_listed():
    text = "1. e4 e5 2. Ke4 Nf6 *\n\n" + GAME.format(white="a", black="b")
    assert [g["white"] for g in games_in(text)] == ["a"]
    assert len(games_in('[Variant "standard"]\n\n1. e4 e5 *')) == 1


@pytest.mark.parametrize(
    "link",
    [
        "https://lichess.org/AbCd1234",
        "lichess.org/AbCd1234/black#12",
        " https://lichess.org/AbCd1234wxyz ",
    ],
)
def test_a_lichess_link(link):
    asked = []

    def fetch(url, accept):
        asked.append(url)
        return GAME.format(white="a", black="b").encode()

    assert is_link(link)
    assert "Qh5" in game_from_link(link, fetch)
    assert asked[0].startswith("https://lichess.org/game/export/AbCd1234?")


@pytest.mark.parametrize(
    "link, words",
    [
        ("https://www.chess.com/game/live/123456789", "player name"),
        ("https://lichess.org/training/abc", "does not lead"),
        ("https://lichess.org/@/someone", "does not lead"),
    ],
)
def test_other_links_say_what_to_do(link, words):
    assert is_link(link)
    with pytest.raises(ImportFailed, match=words):
        game_from_link(link, lambda url, accept: b"")


def test_a_pgn_that_mentions_a_link_is_not_a_link():
    assert not is_link('[Site "https://lichess.org/AbCd1234"]\n\n1. e4 e5')


def test_files_from_older_programs_keep_their_accents():
    assert decode("Müller".encode("cp1252")) == "Müller"
    assert decode("Müller".encode("utf-8-sig")) == "Müller"


def test_newer_versions():
    assert newer_version(lambda: {"tag_name": "v2.10.0"}, "2.9.1") == "2.10.0"
    assert newer_version(lambda: {"tag_name": "v3.0.0"}, "3.0.0") is None
    assert newer_version(lambda: {"tag_name": "v2.1.0"}, "3.0.0") is None
    with pytest.raises(ValueError):
        newer_version(lambda: {"tag_name": "nightly"}, "3.0.0")


def archive(kind, files):
    data = io.BytesIO()
    if kind == "zip":
        with zipfile.ZipFile(data, "w") as out:
            for name, content in files.items():
                out.writestr(name, content)
    else:
        with tarfile.open(fileobj=data, mode="w:gz") as out:
            for name, content in files.items():
                info = tarfile.TarInfo(name)
                info.size = len(content)
                out.addfile(info, io.BytesIO(content))
    return data.getvalue()


@pytest.mark.parametrize(
    "name, program",
    [
        ("stockfish-linux-x86-64-universal.tar.gz", "stockfish-linux-x86-64-universal"),
        ("stockfish-windows-x86-64-universal.zip", "stockfish-windows-x86-64-universal.exe"),
    ],
)
def test_unpacking_replaces_an_old_engine(tmp_path, name, program):
    folder = tmp_path / "stockfish"
    folder.mkdir()
    (folder / "old").write_text("old")
    data = archive(
        "zip" if name.endswith("zip") else "tar",
        {f"stockfish/{program}": b"new", "stockfish/README.md": b"hi"},
    )
    path = unpack(name, data, hashlib.sha256(data).hexdigest(), folder)
    assert path.read_bytes() == b"new" and path.name == program
    assert not (folder / "old").exists()
    assert [p.name for p in tmp_path.iterdir()] == ["stockfish"]


def test_a_changed_download_is_never_unpacked(tmp_path):
    data = archive("tar", {"stockfish/stockfish-linux-x86-64-universal": b"evil"})
    with pytest.raises(InstallError, match="checksum"):
        unpack("stockfish-linux-x86-64-universal.tar.gz", data, "0" * 64, tmp_path / "stockfish")
    assert list(tmp_path.iterdir()) == []


def test_the_right_download_for_each_computer():
    assert file_for_this_computer("Windows", "AMD64")[0] == "stockfish-windows-x86-64-universal.zip"
    assert file_for_this_computer("Darwin", "arm64")[0] == "stockfish-macos-universal.tar.gz"
    assert file_for_this_computer("Linux", "aarch64")[0] == "stockfish-linux-arm64-universal.tar.gz"
    with pytest.raises(InstallError, match="Settings"):
        file_for_this_computer("Linux", "riscv64")


def test_a_chosen_engine_comes_first(tmp_path):
    engine = tmp_path / "my-engine"
    engine.write_text("")
    assert find_stockfish(str(engine)) == str(engine)
