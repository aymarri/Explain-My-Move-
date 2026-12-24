import time

import pytest

from explain_my_move.engine import EngineMissing
from explain_my_move.explain import Line
from explain_my_move.scoring import Score
from explain_my_move.server import Visitors, create_app
from tests.test_review import FOOLS_MATE


class FakeEngines:
    """Answers at once: every position is level, unless there is a mate in one."""

    name = "fake"
    ready = True

    def path(self):
        return "/fake" if self.ready else None

    def for_reviews(self):
        return self

    def analyse_all(self, boards, depth):
        return iter(self.look(list(boards), depth))

    def look(self, boards, depth):
        if not self.ready:
            raise EngineMissing("Stockfish is not installed yet.")
        return [self.answer(board) for board in boards]

    def answer(self, board):
        if board.is_game_over():
            return [Line(Score.of_finished_game(board), ())]
        moves = list(board.legal_moves)
        for move in moves:
            if board.gives_checkmate(move):
                return [Line(Score(mate=1 if board.turn else -1), (move,))]
        return [Line(Score(cp=0), (move,)) for move in moves[:3]]

    def close(self):
        pass


@pytest.fixture
def engines():
    return FakeEngines()


@pytest.fixture
def client(tmp_path, engines):
    def games(site, player, limit):
        return [{"white": player, "pgn": FOOLS_MATE}]

    return create_app(tmp_path, games, engines).test_client()


def wait_for(client, job_id):
    for _ in range(200):
        job = client.get(f"/api/jobs/{job_id}").json
        if job["status"] in ("done", "failed", "cancelled"):
            return job
        time.sleep(0.02)
    raise AssertionError("the job never finished")


def review(client, **extra):
    started = client.post("/api/review", json={"pgn": FOOLS_MATE, **extra}).json
    return wait_for(client, started["job"]["id"])["result"]["game_id"]


def test_reviewing_saving_and_exporting(client):
    started = client.post("/api/review", json={"pgn": FOOLS_MATE, "side": "white"}).json
    assert [m["san"] for m in started["game"]["moves"]] == ["f3", "e5", "g4", "Qh4#"]
    job = wait_for(client, started["job"]["id"])
    assert job["status"] == "done" and len(job["items"]) == 4
    game_id = job["result"]["game_id"]
    assert client.get("/api/games").json["games"][0]["side"] == "white"
    saved = client.get(f"/api/games/{game_id}").json
    assert saved["review"]["moves"][3]["grade"] == "Best"
    export = client.get(f"/api/games/{game_id}/pgn")
    assert "attachment" in export.headers["Content-Disposition"] and b"Qh4#" in export.data
    assert client.delete(f"/api/games/{game_id}", json={}).json == {"ok": True}
    assert client.get(f"/api/games/{game_id}").status_code == 404


def test_long_files_say_that_there_is_more(client, monkeypatch):
    monkeypatch.setattr("explain_my_move.server.MAX_LISTED", 2)
    three = client.post("/api/read", json={"pgn": "\n\n".join([FOOLS_MATE] * 3)}).json
    two = client.post("/api/read", json={"pgn": "\n\n".join([FOOLS_MATE] * 2)}).json
    assert (len(three["games"]), three["more"]) == (2, True)
    assert (len(two["games"]), two["more"]) == (2, False)


def test_trying_moves_and_lines(client):
    move = client.post("/api/move", json={"fen": "", "move": "e2e4"}).json
    assert move["san"] == "e4" and move["explanation"]["points"]
    line = client.post("/api/line", json={"fen": "", "moves": ["e4", "e5", "Nf3"]}).json["moves"]
    assert [m["number"] for m in line] == [1, 1, 2]
    ideas = client.post("/api/ideas", json={"fen": ""}).json
    assert len(ideas["ideas"]) == 3 and ideas["turn"] == "white"


def test_legal_moves(client):
    data = client.get("/api/legal?fen=").json
    assert data["targets"]["e2"] == ["e3", "e4"] or set(data["targets"]["e2"]) == {"e3", "e4"}
    promotion = client.get("/api/legal?fen=8/P6k/8/8/8/8/8/K7 w - - 0 1").json
    assert promotion["targets"]["a7"] == ["a8"]  # four promotions, but one square


def test_practice_answers(client, engines):
    game_id = review(client, side="white")
    body = {"game_id": game_id, "ply": 3, "move": "g2g4"}
    assert client.post("/api/practice", json=body).json["solved"] is False
    solved = client.post("/api/practice", json={**body, "move": "e2e4"}).json
    assert solved["solved"] is True and solved["plan"]["days"] == 1
    again = client.post("/api/practice", json={**body, "move": "d2d4", "first": False}).json
    assert again["plan"] is None  # only the first answer counts


@pytest.mark.parametrize(
    "path, body, words",
    [
        ("/api/review", {"pgn": "hello"}, "No moves were found"),
        ("/api/read", {"pgn": "1. e4 e5 2. Ke4 Nf6"}, "could not be read past"),
        ("/api/review", {"pgn": FOOLS_MATE, "depth": "endless"}, "depth must be one of"),
        ("/api/move", {"fen": "nonsense", "move": "e4"}, "not a valid FEN"),
        ("/api/move", {"fen": "", "move": "e2e5"}, "not legal"),
        ("/api/move", {"fen": "", "move": "banana"}, "not a move"),
        ("/api/settings", {"engine_path": "/no/such/file"}, "no file"),
        ("/api/settings", {"theme": "pink"}, "Invalid value"),
        ("/api/line", {"fen": "", "moves": ["e4", "e4"]}, "not a move"),
    ],
)
def test_mistakes_get_a_useful_message(client, path, body, words):
    reply = client.post(path, json=body)
    assert reply.status_code == 400
    assert words in reply.json["error"]


def test_without_an_engine_the_page_is_told_so(client, engines):
    engines.ready = False
    assert client.get("/api/state").json["engine"]["ready"] is False
    reply = client.post("/api/review", json={"pgn": FOOLS_MATE})
    assert reply.status_code == 503 and reply.json["engine_missing"] is True


def test_other_websites_are_locked_out(client):
    assert client.get("/api/state", headers={"Host": "evil.example"}).status_code == 403
    assert client.get("/api/state", headers={"Host": "127.0.0.1.evil.example"}).status_code == 403
    evil = {"Origin": "https://evil.example"}
    assert client.post("/api/settings", json={}, headers=evil).status_code == 403
    # A form on another site can send text without asking, but not JSON.
    assert client.post("/api/settings", data="{}", content_type="text/plain").status_code == 415
    assert client.get("/api/state", headers={"Host": "localhost:8421"}).status_code == 200


def test_files_outside_the_web_folder_cannot_be_read(client):
    assert client.get("/").status_code == 200
    assert client.get("/web/app.css").status_code == 200
    assert client.get("/web/../server.py").status_code == 404
    assert client.get("/web/%2e%2e/server.py").status_code == 404


def test_importing(client):
    games = client.post("/api/import", json={"site": "lichess", "player": "ann"}).json["games"]
    assert games[0]["white"] == "ann"


def test_the_app_knows_when_the_last_page_closes():
    visitors = Visitors()
    assert not visitors.any_yet
    with visitors:
        assert visitors.any_yet and visitors.gone_for() == 0
    time.sleep(0.02)
    assert visitors.gone_for() > 0
