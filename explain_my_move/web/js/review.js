import { follow, get, legal, patch, post, remove } from "./api.js";
import { Board } from "./board.js";
import { badge, ideasCard, levelChoice, moveCard } from "./card.js";
import { button, choice, accuracy, el, icon, moveName, plural } from "./dom.js";
import { WinGraph } from "./graph.js";

const START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";
const GRADES = ["Brilliant", "Great", "Best", "Excellent", "Good", "Book", "Forced", "Inaccuracy", "Mistake", "Blunder"];

// The review screen: one game, and any moves the user wants to try in it.
export class ReviewPage {
  constructor(app) {
    this.app = app;
    this.moves = [];
    this.ply = 0;
    this.trial = null; // moves tried on the board: { from, moves, at }
    this.leaving = new AbortController();

    this.board = new Board({ onmove: (uci, fen) => this.#tryMove(uci, fen) });
    this.graph = new WinGraph({ onpick: (ply) => this.go(ply) });
    this.bar = el("div", { class: "eval", role: "img" }, el("i"), el("span"));
    this.names = { white: el("p", { class: "player" }), black: el("p", { class: "player" }) };
    this.side = el("div", { class: "side-panel" });
    this.list = el("div", { class: "moves" });
    this.progress = el("div", { class: "progress", hidden: true });
    const step = (label, sign, run) => button(icon(sign), run, { "aria-label": label, title: label });
    this.controls = el("div", { class: "controls" }, el(
      "div",
      {},
      step("First position", "first", () => this.go(0)),
      step("Back", "back", () => this.step(-1)),
      step("Forward", "forward", () => this.step(1)),
      step("Last position", "last", () => this.go(this.moves.length)),
      button(el("span", {}, "Next key", el("span", { class: "extra" }, " moment")), () => this.nextKey(1), { class: "key", "aria-label": "Next key moment" }),
      button("Best moves", () => this.#showIdeas()),
      button("Flip", () => this.flip(), { title: "Turn the board around" }),
    ));
    this.top = el("div", { class: "seat" });
    this.bottom = el("div", { class: "seat" });
    this.node = el(
      "div",
      { class: "review" },
      el(
        "section",
        { class: "table", "aria-label": "Board" },
        this.top,
        el("div", { class: "board-row" }, this.bar, this.board.node),
        this.bottom,
        this.controls,
        this.graph.node,
      ),
      el("section", { class: "notes", "aria-label": "Explanation" }, this.progress, this.side, this.list),
    );
  }

  leave() {
    this.leaving.abort();
  }

  // Three ways in: a saved game, a review that is still running, or a bare position.

  async openSaved(id, ply = 0) {
    const game = await get(`/api/games/${id}`);
    this.id = id;
    this.mine = game.side;
    this.headers = game.review.headers;
    this.start = game.review.start_fen;
    this.moves = game.review.moves;
    this.summary = game.review.summary;
    this.total = this.moves.length;
    this.#ready(ply);
  }

  async openRunning(started) {
    this.mine = started.side;
    this.headers = started.game.headers;
    this.start = started.game.start_fen;
    this.moves = started.game.moves;
    this.total = this.moves.length;
    this.#ready(0);
    let count = 0;
    const job = await follow(
      started.job.id,
      (update) => {
        for (const move of update.items) this.moves[count++] = move;
        this.#showProgress(update);
        if (update.items.length) {
          this.#drawGraph();
          this.#drawList();
          if (this.ply && this.ply > count - update.items.length && this.ply <= count) this.#draw();
        }
      },
      this.leaving.signal,
    );
    if (!job) return;
    this.progress.hidden = true;
    if (job.status === "failed") throw new Error(job.error);
    if (job.status === "cancelled") return void (location.hash = "#/new");
    this.id = job.result.game_id;
    this.summary = job.result.summary;
    this.#keepAddress();
    this.app.refresh();
    if (this.onOverview) this.#draw();
    else this.#drawBar();
    this.#drawSeats();
  }

  openPosition(fen) {
    this.start = fen || START;
    this.headers = null;
    this.total = 0;
    this.graph.node.hidden = true;
    this.list.hidden = true;
    this.#ready(0);
  }

  #ready(ply) {
    this.board.turn(this.mine ?? (this.headers ? "white" : this.start.split(" ")[1] === "w" ? "white" : "black"));
    this.#drawGraph();
    this.#drawList();
    this.#drawSeats();
    this.go(ply);
  }

  // Moving around

  go(ply) {
    this.trial = null;
    this.ply = Math.max(0, Math.min(this.moves.length, ply));
    if (this.id) this.#keepAddress();
    this.#draw();
  }

  // Reloading the page then opens the same move.
  #keepAddress() {
    history.replaceState(null, "", `#/game/${this.id}${this.ply ? `/${this.ply}` : ""}`);
  }

  redraw() {
    this.#draw();
  }

  step(by) {
    if (!this.trial) return this.go(this.ply + by);
    const at = this.trial.at + by;
    if (at < 0) return this.go(this.ply);
    if (at < this.trial.moves.length) {
      this.trial.at = at;
      this.#draw();
    }
  }

  nextKey(by) {
    const keys = this.summary?.key_plies ?? [];
    const next = by > 0 ? keys.find((k) => k > this.ply) ?? keys[0] : [...keys].reverse().find((k) => k < this.ply) ?? keys.at(-1);
    if (next) this.go(next);
  }

  flip() {
    this.board.turn(this.board.orientation === "white" ? "black" : "white");
    this.#drawSeats();
    this.#drawBar();
  }

  keydown(event) {
    const actions = {
      ArrowLeft: () => this.step(-1),
      ArrowRight: () => this.step(1),
      Home: () => this.go(0),
      End: () => this.go(this.moves.length),
      Escape: () => this.go(this.ply),
      f: () => this.flip(),
      n: () => this.nextKey(1),
      p: () => this.nextKey(-1),
      b: () => this.#showIdeas(),
    };
    const action = actions[event.key];
    if (!action) return;
    event.preventDefault();
    action();
  }

  // The move being looked at, or null at the starting position.
  get current() {
    if (this.trial) return this.trial.moves[this.trial.at];
    return this.moves[this.ply - 1] ?? null;
  }

  get fen() {
    return this.current?.fen_after ?? this.start;
  }

  // Trying things out

  async #tryMove(uci, fen) {
    const moves = this.trial ? this.trial.moves.slice(0, this.trial.at + 1) : [];
    const { ply, trial } = this;
    const at = trial?.at;
    this.#note("Thinking about your move...");
    try {
      const move = await post("/api/move", { fen, move: uci });
      if (this.leaving.signal.aborted) return;
      if (this.ply !== ply || this.trial !== trial || this.trial?.at !== at) return; // moved on
      this.trial = { moves: [...moves, move], at: moves.length };
      this.#draw();
    } catch (error) {
      this.#draw();
      this.app.fail(error);
    }
  }

  async #play(fen, sans, index) {
    try {
      const { moves } = await post("/api/line", { fen, moves: sans });
      this.trial = { moves, at: index };
      this.#draw();
    } catch (error) {
      this.app.fail(error);
    }
  }

  async #showIdeas() {
    const { fen } = this;
    this.#note("Looking for the best moves...");
    let data;
    try {
      data = await post("/api/ideas", { fen });
    } catch (error) {
      this.#draw();
      return this.app.fail(error);
    }
    if (this.fen !== fen) return;
    const arrow = (idea) => [idea.uci.slice(0, 2), idea.uci.slice(2, 4)];
    const all = () => this.board.point({ arrows: data.ideas.slice(0, 1).map(arrow) });
    this.side.replaceChildren(
      ideasCard(this.app, data, {
        close: () => this.#draw(),
        pick: (uci) => this.#tryMove(uci, fen),
        hover: (idea) => this.board.point({ arrows: [arrow(idea)] }),
        leave: all,
      }),
    );
    all();
  }

  #note(text) {
    this.onOverview = false;
    this.side.replaceChildren(el("article", { class: "card waiting", role: "status" }, text));
  }

  // Drawing

  #draw() {
    const move = this.current;
    this.#showPosition();
    this.#drawBar();
    this.graph.at(this.ply);
    this.#markCurrent();
    this.onOverview = !this.trial && !move;
    if (this.trial) this.side.replaceChildren(this.#trialPanel(move));
    else if (!move) this.side.replaceChildren(this.#overview());
    else if (move.explanation) this.side.replaceChildren(this.#explained(move));
    else this.#note("This move has not been reviewed yet.");
  }

  // Shows the current position with the arrows of its main reason.
  #showPosition() {
    const move = this.current;
    const { fen } = this;
    const main = move?.explanation?.points.find((p) => !p.kind.startsWith("misses_"));
    this.board.show({
      fen,
      last: move ? [move.uci.slice(0, 2), move.uci.slice(2, 4)] : null,
      squares: main?.squares,
      arrows: main?.arrows,
      tone: main?.tone,
    });
    legal(fen).then((moves) => this.board.allow(fen, moves), (error) => this.app.fail(error));
  }

  #explained(move, tag) {
    const hooks = {
      peek: (point, place) => this.#peek(move, point, place),
      unpeek: () => {
        this.peeking = null;
        this.#showPosition();
      },
      play: (fen, sans, index) => this.#play(fen, sans, index),
    };
    return el("div", {}, moveCard(this.app, move, hooks, { tag }), el("div", { class: "card-foot" }, levelChoice(this.app)));
  }

  // Shows what one sentence is about while the pointer rests on it.
  async #peek(move, point, place) {
    const turn = (this.peeking = {});
    const marks = { squares: point.squares, arrows: point.arrows, tone: point.tone };
    if (place === "after") {
      this.#showPosition();
      return this.board.point(marks);
    }
    const best = [[move.best_uci.slice(0, 2), move.best_uci.slice(2, 4)]];
    if (place === "before") {
      return this.board.show({ fen: move.fen_before, squares: point.squares, arrows: best, tone: "good" });
    }
    const { moves } = await post("/api/line", { fen: move.fen_before, moves: [move.explanation.better_move] });
    if (this.peeking !== turn) return;
    this.board.show({ fen: moves[0].fen_after, last: best[0], ...marks, tone: "good" });
  }

  #trialPanel(move) {
    const back = button(this.headers ? "Back to the game" : "Start again", () => this.go(this.ply), { class: "primary" });
    const trail = el(
      "p",
      { class: "line trail" },
      this.trial.moves.map((m, i) => [
        button(m.color === "white" || i === 0 ? moveName(m) : m.san, () => {
          this.trial.at = i;
          this.#draw();
        }, { "aria-current": i === this.trial.at ? "true" : null }),
        " ",
      ]),
    );
    const card = move.explanation
      ? this.#explained(move, "Your idea")
      : el("article", { class: "card" }, el("p", { class: "tag" }, "Playing through a line"),
          el("h2", {}, moveName(move)),
          el("p", { class: "standing" }, "Step through with the arrow keys, or play your own move on the board to ask about it."));
    return el("div", {}, el("div", { class: "trial-bar" }, back, trail), card);
  }

  #overview() {
    if (!this.headers) {
      return el("article", { class: "card" }, el("h2", {}, "Ask about any move"),
        el("p", {}, "Play a move on the board to hear whether it is good and why. Press Best moves to see what the engine would choose."));
    }
    if (!this.summary) {
      return el("article", { class: "card" }, el("h2", {}, "Reviewing the game"),
        el("p", {}, "You can already step through the moves. Each one is explained as soon as it is ready."));
    }
    const { summary } = this;
    const column = (side) => {
      const data = summary[side];
      return el("div", { class: `column ${this.mine === side ? "mine" : ""}` },
        el("h3", {}, el("i", { class: `disc ${side}` }), this.headers[side === "white" ? "White" : "Black"] ?? "?"),
        el("p", { class: "big" }, accuracy(data.accuracy), el("small", {}, "accuracy")));
    };
    const used = GRADES.filter((g) => summary.white.grades[g] || summary.black.grades[g]);
    const phases = ["Opening", "Middlegame", "Endgame"].filter((p) => summary.white.phases[p] || summary.black.phases[p]);
    const row = (label, white, black) => el("tr", {}, el("td", {}, white), el("th", { scope: "row" }, label), el("td", {}, black));
    return el(
      "article",
      { class: "card overview" },
      summary.opening && el("p", { class: "tag" }, `${summary.opening[0]} ${summary.opening[1]}`),
      el("p", { class: "story" }, summary.story),
      el("div", { class: "columns" }, column("white"), column("black")),
      el(
        "table",
        {},
        el("thead", {}, el("tr", {}, el("th", { scope: "col" }, "White"), el("th", { scope: "col" }, "Moves"), el("th", { scope: "col" }, "Black"))),
        el("tbody", {}, used.map((g) => row(badge({ grade: g, symbol: SYMBOLS[g] }), summary.white.grades[g] ?? 0, summary.black.grades[g] ?? 0))),
        el("thead", {}, el("tr", {}, el("th"), el("th", { scope: "col" }, "Accuracy by phase"), el("th"))),
        el("tbody", {}, phases.map((p) => row(p, summary.white.phases[p]?.toFixed(1) ?? "-", summary.black.phases[p]?.toFixed(1) ?? "-"))),
      ),
      summary.key_plies.length > 0 && el("h3", {}, "Key moments"),
      el("ul", { class: "key-moments" }, summary.key_plies.map((ply) => {
        const m = this.moves[ply - 1];
        return el("li", {}, button([el("b", {}, moveName(m)), badge(m), el("span", {}, m.explanation.points[0]?.label)], () => this.go(ply)));
      })),
      el("div", { class: "whose" }, el("span", {}, "You played"),
        choice("Which side were you?", [["white", "White"], ["black", "Black"], ["", "Neither"]], this.mine ?? "", (side) => this.#setSide(side || null))),
      el("div", { class: "actions" },
        el("a", { class: "button", href: `/api/games/${this.id}/pgn`, download: "" }, "Download annotated PGN"),
        this.#deleteButton()),
    );
  }

  async #setSide(side) {
    try {
      await patch(`/api/games/${this.id}`, { side });
      this.mine = side;
      if (side) this.board.turn(side);
      this.#drawSeats();
      this.#drawBar();
      this.app.refresh();
    } catch (error) {
      this.app.fail(error);
    }
  }

  #deleteButton() {
    const node = button("Delete game", async () => {
      if (!node.classList.contains("sure")) {
        node.classList.add("sure");
        node.textContent = "Really delete it?";
        return;
      }
      try {
        await remove(`/api/games/${this.id}`);
        this.app.refresh();
        location.hash = "#/games";
      } catch (error) {
        this.app.fail(error);
      }
    }, { class: "quiet" });
    return node;
  }

  #showProgress(job) {
    this.progress.hidden = false;
    const text = job.status === "waiting" ? "Waiting for another review to finish" : `Reviewing move ${Math.ceil(job.done / 2)} of ${Math.ceil(job.total / 2)}`;
    this.progress.replaceChildren(
      el("span", { role: "status" }, text),
      el("progress", { max: job.total || 1, value: job.done, "aria-label": "Review progress" }),
      button("Stop", () => remove(`/api/jobs/${job.id}`).catch((error) => this.app.fail(error)), { class: "quiet" }),
    );
  }

  #drawBar() {
    const score = this.current?.score ?? this.moves[0]?.best_score;
    this.bar.classList.toggle("flipped", this.board.orientation === "black");
    this.bar.setAttribute("aria-label", score ? `${score.words}, ${score.text}` : "Not reviewed yet");
    if (!score) {
      this.bar.firstChild.style.transform = "scaleY(0.5)";
      this.bar.lastChild.textContent = "";
      return;
    }
    this.bar.firstChild.style.transform = `scaleY(${score.win / 100})`;
    this.bar.lastChild.textContent = short(score);
    this.bar.classList.toggle("white-ahead", score.win >= 50);
  }

  #drawGraph() {
    const done = this.moves.filter((m) => m.score);
    const start = this.moves[0]?.best_score?.win ?? 50;
    this.graph.draw(done, start, this.total);
    this.graph.at(this.ply);
  }

  #drawSeats() {
    if (!this.headers) return;
    const seat = (side) => {
      const name = this.headers[side === "white" ? "White" : "Black"] ?? "?";
      const rating = this.headers[side === "white" ? "WhiteElo" : "BlackElo"];
      const value = this.summary?.[side].accuracy;
      return [
        el("i", { class: `disc ${side}` }), el("b", {}, name), rating && rating !== "?" && el("span", {}, rating),
        this.mine === side && el("span", { class: "you" }, "You"),
        value != null && el("span", { class: "accuracy" }, `${accuracy(value)} accuracy`),
      ];
    };
    const low = this.board.orientation;
    this.bottom.replaceChildren(...seat(low).filter(Boolean));
    this.top.replaceChildren(...seat(low === "white" ? "black" : "white").filter(Boolean));
  }

  #drawList() {
    const rows = [];
    for (const move of this.moves) {
      if (move.color === "white" || rows.length === 0) {
        rows.push(el("li", {}, el("span", {}, `${move.number}.`), move.color === "black" && el("span", { class: "gap" }, "...")));
      }
      rows.at(-1).append(
        button([move.san, move.symbol && el("i", { class: `g-${move.grade}` }, move.symbol)], () => this.go(move.ply), {
          "data-ply": String(move.ply),
          title: move.grade,
        }),
      );
    }
    this.list.replaceChildren(el("h2", { class: "quiet-title" }, `${plural(rows.length, "move")}`), el("ol", {}, rows));
    this.#markCurrent();
  }

  #markCurrent() {
    this.list.querySelector("[aria-current]")?.removeAttribute("aria-current");
    const node = this.list.querySelector(`[data-ply="${this.ply}"]`);
    if (!node) return;
    node.setAttribute("aria-current", "true");
    // Scroll only the list, never the whole page.
    const box = node.closest("ol");
    const row = node.parentNode;
    if (row.offsetTop < box.scrollTop || row.offsetTop + row.offsetHeight > box.scrollTop + box.clientHeight) {
      box.scrollTop = row.offsetTop - box.clientHeight / 2;
    }
  }
}

// The score in at most four characters, to fit in the narrow bar.
function short(score) {
  if (score.winner) return "";
  if (score.mate !== null) return `M${Math.abs(score.mate)}`;
  const pawns = Math.abs(score.cp / 100);
  return pawns.toFixed(pawns < 9.95 ? 1 : 0);
}

const SYMBOLS = { Brilliant: "!!", Great: "!", Inaccuracy: "?!", Mistake: "?", Blunder: "??" };
