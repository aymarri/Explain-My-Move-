import { get, legal, post } from "./api.js";
import { Board } from "./board.js";
import { levelChoice, moveCard } from "./card.js";
import { button, el, moveName, plural } from "./dom.js";

// Practice: positions from the user's own games where they went wrong.
export class PracticePage {
  constructor(app) {
    this.app = app;
    this.board = new Board({ onmove: (uci) => this.#answer(uci) });
    this.panel = el("section", { class: "notes" });
    this.node = el("div", { class: "review practice" },
      el("section", { class: "table", "aria-label": "Board" }, el("div", { class: "board-row" }, this.board.node)), this.panel);
  }

  async next() {
    const { counts, item } = await get("/api/practice");
    this.counts = counts;
    this.item = item;
    this.first = true;
    this.answer = null;
    if (!item) return this.#nothingLeft();
    this.board.turn(item.side);
    this.#ask();
  }

  #ask(message) {
    this.redraw = null;
    const { item } = this;
    this.#reset();
    this.panel.replaceChildren(
      el("article", { class: "card" },
        el("p", { class: "tag" }, `${plural(this.counts.due, "position")} to practise · ${this.counts.solved} solved`),
        el("h1", {}, `${item.side === "white" ? "White" : "Black"} to move`),
        el("p", {}, "Against ", el("b", {}, item.side === "white" ? item.black : item.white), " you played ",
          el("b", {}, moveName({ ...item, color: item.side })), `, a ${item.grade.toLowerCase()}. Find something better.`),
        message && el("p", { class: "standing", role: "status" }, message),
        el("div", { class: "actions" },
          button("Hint", () => this.#hint()),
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

  async #skip() {
    await this.#send(this.item.san);
    await this.next().catch((error) => this.app.fail(error));
  }

  // Without a move, the answer is the original mistake, explained.
  async #answer(uci) {
    const reply = await this.#send(uci ?? this.item.san);
    if (!reply) return this.#ask();
    const wasFirst = this.first;
    this.first = false;
    if (uci && !reply.solved && !reply.move.bad) return this.#ask("That is the move you played in the game. Look for another one.");
    const { move } = reply;
    const heading = !uci ? "What happened in the game" : reply.solved ? (wasFirst ? "Solved" : "That works") : "Not quite";
    this.#result(move, heading, reply, wasFirst);
  }

  async #send(move) {
    try {
      const reply = await post("/api/practice", { game_id: this.item.game_id, ply: this.item.ply, move, first: this.first });
      this.counts = reply.counts;
      this.app.refresh();
      return reply;
    } catch (error) {
      this.app.fail(error);
      return null;
    }
  }

  #result(move, heading, reply, wasFirst) {
    this.redraw = () => this.#result(move, heading, reply, wasFirst);
    const show = () => {
      const main = move.explanation.points.find((p) => !p.kind.startsWith("misses_"));
      this.board.show({ fen: move.fen_after, last: [move.uci.slice(0, 2), move.uci.slice(2, 4)], squares: main?.squares, arrows: main?.arrows, tone: main?.tone });
    };
    const best = move.best_uci && [move.best_uci.slice(0, 2), move.best_uci.slice(2, 4)];
    const hooks = {
      peek: (point, place) => {
        if (place === "after") this.board.point(point);
        else this.board.show({ fen: move.fen_before, arrows: [best] });
      },
      unpeek: show,
      play: async (fen, sans, i) => {
        const { moves } = await post("/api/line", { fen, moves: sans });
        this.board.show({ fen: moves[i].fen_after, last: [moves[i].uci.slice(0, 2), moves[i].uci.slice(2, 4)] });
      },
    };
    show();
    const wait = reply.plan?.days;
    const plan = reply.solved && wasFirst ? `You will see this one again in ${plural(wait, "day")}.` : wasFirst ? "This one will come back later today." : null;
    this.panel.replaceChildren(
      el("p", { class: `verdict ${reply.solved ? "good" : "bad"}`, role: "status" }, heading, plan && el("small", {}, plan)),
      moveCard(this.app, move, hooks),
      el("div", { class: "card-foot" },
        button("Next position", () => this.next().catch((error) => this.app.fail(error)), { class: "primary" }),
        !reply.solved && button("Try again", () => this.#ask()),
        el("a", { class: "button quiet", href: `#/game/${this.item.game_id}/${this.item.ply}` }, "See the game"),
        levelChoice(this.app)));
  }

  #nothingLeft() {
    const { total, solved } = this.counts;
    this.node = el("div", { class: "empty" },
      el("h1", {}, total ? "All done for today" : "Nothing to practise yet"),
      el("p", {}, total
        ? `You have solved ${solved} of ${plural(total, "position")}. They come back over the next days and weeks, so they stick.`
        : "Review some games and say which side you played. Your mistakes then turn into puzzles here."),
      el("a", { class: "button primary", href: "#/new" }, "Review a game"));
    if (this.app.page === this) document.getElementById("main").replaceChildren(this.node);
  }
}
