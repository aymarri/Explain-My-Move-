import { get, legal, post } from "./api.js";
import { Board } from "./board.js";
import { copyPosition, levelChoice, moveCard } from "./card.js";
import { button, el, moveName, plural } from "./dom.js";
import { playSound } from "./sound.js";

// Practice: positions from the user's own games where they went wrong. Either
// whatever is due today, or all of them from one game.
export class PracticePage {
  constructor(app, gameId = null) {
    this.app = app;
    this.gameId = gameId;
    this.at = -1;
    this.solved = 0;
    this.leaving = new AbortController();
    this.board = new Board({ onmove: (uci) => this.#answer(uci) });
    this.panel = el("section", { class: "notes" });
    this.node = el("div", { class: "review practice" },
      el("section", { class: "table", "aria-label": "Board" }, el("div", { class: "board-row" }, this.board.node)), this.panel);
  }

  leave() {
    this.leaving.abort();
  }

  async next() {
    let item;
    if (this.gameId) {
      this.items ??= (await get(`/api/practice?game=${this.gameId}`)).items;
      this.at += 1;
      item = this.items[this.at];
    } else {
      ({ counts: this.counts, item } = await get("/api/practice"));
    }
    if (this.leaving.signal.aborted) return;
    this.item = item;
    this.first = true;
    if (!item) return this.#nothingLeft();
    this.board.turn(item.side);
    this.#ask();
  }

  keydown(event) {
    const key = event.key.toLowerCase();
    const run = key === "h" && this.asking ? () => this.#hint() : key === "n" && !this.asking ? () => this.#go() : null;
    if (!run) return;
    event.preventDefault();
    run();
  }

  #go() {
    return this.next().catch((error) => this.app.fail(error));
  }

  #ask(message) {
    this.redraw = null;
    this.asking = true;
    const { item } = this;
    this.#reset();
    this.status = el("p", { class: "standing", role: "status" }, message);
    this.panel.replaceChildren(
      el("article", { class: "card" },
        el("p", { class: "tag" }, this.gameId
          ? `Mistake ${this.at + 1} of ${this.items.length} in this game`
          : `${plural(this.counts.due, "position")} to practise · ${this.counts.solved} solved`),
        el("h1", {}, `${item.side === "white" ? "White" : "Black"} to move`),
        el("p", {}, "Against ", el("b", {}, item.side === "white" ? item.black : item.white), " you played ",
          el("b", {}, moveName({ ...item, color: item.side })), `, a ${item.grade.toLowerCase()}. Find something better.`),
        this.status,
        el("div", { class: "actions" },
          button("Hint", () => this.#hint(), { title: "Shows which piece should move" }),
          button("Show the answer", () => this.#answer(null)),
          button("Skip", () => this.#skip(), { class: "quiet" }))));
  }

  // Marks the piece that should move, without saying where it goes.
  #hint() {
    if (this.item.best) this.board.point({ squares: [this.item.best.slice(0, 2)], tone: "good" });
  }

  #reset() {
    const { fen } = this.item;
    this.board.show({ fen });
    legal(fen).then((moves) => this.board.allow(fen, moves), (error) => this.app.fail(error));
  }

  // Puts the position behind the others for today. It does not count as an answer.
  async #skip() {
    const { game_id, ply } = this.item;
    if (!this.gameId) {
      try {
        await post("/api/practice/skip", { game_id, ply });
      } catch (error) {
        return this.app.fail(error);
      }
    }
    await this.#go();
  }

  // Without a move, the answer is the original mistake, explained.
  async #answer(uci) {
    const { item, first } = this;
    this.status.textContent = uci ? "Looking at your move" : "";
    for (const node of this.panel.querySelectorAll("button")) node.disabled = true;
    let reply;
    try {
      reply = await post("/api/practice", { game_id: item.game_id, ply: item.ply, first, move: uci, give_up: !uci });
    } catch (error) {
      if (this.item === item) this.#ask();
      return this.app.fail(error);
    }
    this.app.refresh();
    if (this.item !== item || this.leaving.signal.aborted) return;
    if (reply.repeated) return this.#ask("That is the move you played in the game. Look for another one.");
    this.counts = reply.counts;
    this.first = false;
    this.asking = false;
    if (first && reply.solved) this.solved += 1;
    if (uci && this.app.settings.sound === "on") playSound(reply.move.san);
    const heading = !uci ? "What happened in the game" : reply.solved ? (first ? "Solved" : "That works") : "Not quite";
    this.#result(reply, heading, first);
  }

  #result(reply, heading, first) {
    const { move } = reply;
    this.redraw = () => this.#result(reply, heading, first);
    const show = () => {
      const main = move.explanation.points.find((p) => !p.kind.startsWith("misses_"));
      this.board.show({
        fen: move.fen_after,
        last: [move.uci.slice(0, 2), move.uci.slice(2, 4)],
        squares: main?.squares, arrows: main?.arrows, tone: main?.tone,
        mark: move.symbol && { square: move.uci.slice(2, 4), grade: move.grade, symbol: move.symbol },
      });
    };
    const best = move.best_uci && [move.best_uci.slice(0, 2), move.best_uci.slice(2, 4)];
    const line = async (fen, sans, i, marks = {}) => {
      try {
        const { moves } = await post("/api/line", { fen, moves: sans });
        this.board.show({ fen: moves[i].fen_after, last: [moves[i].uci.slice(0, 2), moves[i].uci.slice(2, 4)], ...marks });
      } catch (error) {
        this.app.fail(error);
      }
    };
    const hooks = {
      peek: (point, place) => {
        if (place === "after") this.board.point(point);
        else this.board.show({ fen: move.fen_before, arrows: best ? [best] : [] });
      },
      unpeek: show,
      play: line,
    };
    show();
    const days = reply.plan?.days;
    const plan = !first ? null : reply.solved ? `You will see this one again in ${plural(days, "day")}` : "This one comes back later today";
    this.panel.replaceChildren(
      el("p", { class: `verdict ${reply.solved ? "good" : "bad"}`, role: "status" }, heading, plan && el("small", {}, plan)),
      moveCard(this.app, move, hooks),
      el("div", { class: "card-foot" },
        button("Next position", () => this.#go(), { class: "primary" }),
        !reply.solved && button("Try again", () => this.#ask()),
        el("a", { class: "button quiet", href: `#/game/${this.item.game_id}/${this.item.ply}` }, "See the game")),
      el("div", { class: "card-foot" }, levelChoice(this.app), copyPosition(move.fen_after)));
  }

  #nothingLeft() {
    if (this.gameId) {
      const total = this.items.length;
      this.node = empty(
        total ? `${this.solved} of ${total} solved at the first try` : "Nothing to practise in this game",
        total ? "The ones you missed come back in Practice until you find them." : "Say which side you played, or pick another game. Only clear mistakes turn into puzzles.",
        el("a", { class: "button primary", href: `#/game/${this.gameId}` }, "Back to the game"),
        el("a", { class: "button", href: "#/practice" }, "All practice"));
    } else {
      const { total, solved } = this.counts;
      this.node = empty(
        total ? "All done for today" : "Nothing to practise yet",
        total
          ? `You have solved ${solved} of ${plural(total, "position")}. They come back over the next days and weeks, so they stick.`
          : "Review some games and say which side you played. Your mistakes then turn into puzzles here.",
        el("a", { class: "button primary", href: "#/new" }, "Review a game"));
    }
    if (this.app.page === this) document.getElementById("main").replaceChildren(this.node);
  }
}

function empty(title, text, ...actions) {
  return el("div", { class: "empty" }, el("h1", {}, title), el("p", {}, text), el("div", { class: "actions" }, actions));
}
