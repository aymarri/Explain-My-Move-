import { el, moveName, svg } from "./dom.js";
import { isNotable, stamp } from "./grades.js";

// The win-chance graph under the board. Everything below the line is White's
// share, everything above it is Black's.
export class WinGraph {
  constructor({ onpick }) {
    this.onpick = onpick;
    this.area = svg("path", { class: "share" });
    this.line = svg("path", { class: "edge" });
    this.now = el("div", { class: "now" });
    this.dots = el("div", { class: "dots" });
    this.tip = el("div", { class: "tip", hidden: true });
    this.plot = el(
      "div",
      { class: "plot" },
      svg(
        "svg",
        { viewBox: "0 0 100 100", preserveAspectRatio: "none", "aria-hidden": "true" },
        this.area,
        svg("line", { class: "half", x1: 0, x2: 100, y1: 50, y2: 50 }),
        this.line,
      ),
      this.dots, this.now, this.tip,
    );
    this.node = el(
      "figure",
      { class: "graph" },
      el("figcaption", {}, "Winning chances", el("span", {}, "White below the line, Black above")),
      this.plot,
    );
    // Pressing goes to a move, and dragging runs through the game.
    this.plot.addEventListener("pointerdown", (event) => {
      if (event.button !== 0 || !this.moves?.length) return;
      this.plot.setPointerCapture(event.pointerId);
      this.held = true;
      this.#pick(event);
    });
    this.plot.addEventListener("pointermove", (event) => {
      this.#hover(event);
      if (this.held) this.#pick(event);
    });
    for (const end of ["pointerup", "pointercancel"]) this.plot.addEventListener(end, () => (this.held = false));
    this.plot.addEventListener("pointerleave", () => (this.tip.hidden = true));
  }

  // `total` is the length of the whole game, so the graph fills up from the
  // left while a review is still running.
  draw(moves, start, total) {
    this.moves = moves;
    this.total = Math.max(1, total);
    const wins = [start, ...moves.map((m) => m.score.win)];
    const x = (ply) => ((ply / this.total) * 100).toFixed(2);
    const edge = wins.map((win, ply) => `${ply ? "L" : "M"}${x(ply)} ${(100 - win).toFixed(2)}`).join("");
    this.line.setAttribute("d", edge);
    this.area.setAttribute("d", `${edge}L${x(wins.length - 1)} 100L0 100Z`);
    this.dots.replaceChildren(
      ...moves
        .filter(isNotable)
        .map((m) => el("i", { class: `dot g-${m.grade}`, style: `left:${x(m.ply)}%;top:${100 - m.score.win}%` })),
    );
  }

  #pick(event) {
    const ply = this.#plyAt(event);
    if (ply !== this.shown) this.onpick(ply);
  }

  at(ply) {
    this.shown = ply;
    this.now.style.left = `${(ply / (this.total ?? 1)) * 100}%`;
  }

  #plyAt(event) {
    const box = this.plot.getBoundingClientRect();
    const share = Math.min(1, Math.max(0, (event.clientX - box.left) / box.width));
    return Math.min(this.moves.length, Math.round(share * this.total));
  }

  #hover(event) {
    if (!this.moves?.length) return;
    const ply = this.#plyAt(event);
    const move = this.moves[ply - 1];
    this.tip.hidden = !move;
    if (!move) return;
    this.tip.replaceChildren(
      el("strong", {}, `White ${Math.round(move.score.win)}%`),
      `${moveName(move)} `, stamp(move.grade), ` ${move.grade}`,
    );
    const left = (ply / this.total) * 100;
    this.tip.style.left = `${left}%`;
    this.tip.style.translate = left > 75 ? "-100%" : left > 25 ? "-50%" : "0";
  }
}
