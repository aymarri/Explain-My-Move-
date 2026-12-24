import { button, el, piece, svg } from "./dom.js";
import { stamp } from "./grades.js";

const FILES = "abcdefgh";
const PROMOTIONS = [["q", "Queen"], ["n", "Knight"], ["r", "Rook"], ["b", "Bishop"]];
const NAMES = { p: "pawn", n: "knight", b: "bishop", r: "rook", q: "queen", k: "king" };

export function readFen(fen) {
  const pieces = new Map();
  fen.split(" ")[0].split("/").forEach((row, r) => {
    let file = 0;
    for (const char of row) {
      if (/\d/.test(char)) file += Number(char);
      else {
        const color = char === char.toUpperCase() ? "w" : "b";
        pieces.set(`${FILES[file]}${8 - r}`, color + char.toUpperCase());
        file += 1;
      }
    }
  });
  return pieces;
}

// Whether a text is a position rather than a game.
export function isFen(text) {
  const rows = text.trim().split(/\s+/)[0].split("/");
  return rows.length === 8 && rows.every((row) =>
    /^[pnbrqkPNBRQK1-8]+$/.test(row) && [...row].reduce((sum, c) => sum + (Number(c) || 1), 0) === 8);
}

// A chess board. It draws a position and reports moves the user makes, and
// leaves all rules to the server.
//
// The setup page gives `edit` instead of `onmove`: { place(square), move(from,
// to), remove(square), holding() }. Pieces then go anywhere.
export class Board {
  constructor({ onmove, edit = null } = {}) {
    this.onmove = onmove;
    this.edit = edit;
    this.orientation = "white";
    this.targets = {};
    this.pieces = new Map();
    this.selected = null;
    this.drawn = []; // arrows and circles the user drew: [from, to]
    this.squares = el("div", { class: "layer" });
    const dark = [];
    for (let i = 0; i < 64; i += 1) if ((i + (i >> 3)) % 2) dark.push(`M${i % 8} ${i >> 3}h1v1h-1z`);
    const pattern = svg("svg", { class: "layer pattern", viewBox: "0 0 8 8", "aria-hidden": "true" }, svg("path", { d: dark.join("") }));
    this.figures = el("div", { class: "layer figures" });
    this.drawing = svg("svg", { class: "layer arrows", viewBox: "0 0 8 8", "aria-hidden": "true" });
    this.stamps = el("div", { class: "layer" });
    this.letters = el("div", { class: "layer letters", "aria-hidden": "true" });
    this.node = el(
      "div",
      { class: "board", role: "img", "aria-label": "Chess board" },
      pattern, this.squares, this.letters, this.figures, this.drawing, this.stamps,
    );
    this.node.addEventListener("pointerdown", (event) => this.#press(event));
    this.node.addEventListener("pointermove", (event) => this.#drag(event));
    this.node.addEventListener("pointerup", (event) => this.#release(event));
    this.node.addEventListener("pointercancel", () => this.#dropBack());
    // The right button draws, so the usual menu would only be in the way.
    this.node.addEventListener("contextmenu", (event) => event.preventDefault());
    this.#drawLetters();
  }

  // Shows a position. Everything not given is cleared. `mark` is the grade
  // stamped on the square a piece went to: { square, grade, symbol }.
  show({ fen, last = null, check = null, squares = [], arrows = [], tone = "good", mark = null }) {
    if (this.view?.fen !== fen) this.drawn = [];
    this.view = { fen, last, check, squares, arrows, tone, mark };
    this.targets = {};
    this.selected = null;
    this.pressed = null; // the position can change while a piece is being dragged
    this.sketching = null;
    this.#closePicker();
    this.#place(readFen(fen));
    this.#mark();
    this.#drawArrows();
    this.#drawStamp();
    this.node.setAttribute("aria-label", describe(this.pieces, fen));
  }

  // Changes only the arrows and marked squares.
  point({ squares = [], arrows = [], tone = "good" }) {
    Object.assign(this.view, { squares, arrows, tone });
    this.#mark();
    this.#drawArrows();
  }

  allow(fen, legal) {
    if (this.view?.fen !== fen) return; // the user has already moved on
    this.targets = legal.targets;
    this.view.check = legal.check;
    this.node.classList.toggle("can-move", Object.keys(this.targets).length > 0);
    this.#mark();
  }

  turn(orientation) {
    if (orientation === this.orientation) return;
    this.orientation = orientation;
    this.#drawLetters();
    for (const [square, figure] of this.pieces) this.#put(figure.node, square);
    if (this.view) {
      this.#mark();
      this.#drawArrows();
      this.#drawStamp();
    }
  }

  // Column and row on screen, from the top left.
  #spot(square) {
    const file = FILES.indexOf(square[0]);
    const rank = Number(square[1]) - 1;
    return this.orientation === "white" ? [file, 7 - rank] : [7 - file, rank];
  }

  #squareAt(event) {
    const box = this.node.getBoundingClientRect();
    const x = Math.floor(((event.clientX - box.left) / box.width) * 8);
    const y = Math.floor(((event.clientY - box.top) / box.height) * 8);
    if (x < 0 || x > 7 || y < 0 || y > 7) return null;
    return this.orientation === "white" ? `${FILES[x]}${8 - y}` : `${FILES[7 - x]}${y + 1}`;
  }

  #put(node, square) {
    const [x, y] = this.#spot(square);
    node.style.transform = `translate(${x * 100}%, ${y * 100}%)`;
  }

  // Reuses the drawings already on the board, so pieces slide to their new squares.
  #place(wanted) {
    const spare = new Map(this.pieces);
    const next = new Map();
    for (const [square, code] of wanted) {
      if (spare.get(square)?.code === code) {
        next.set(square, spare.get(square));
        spare.delete(square);
      }
    }
    for (const [square, code] of wanted) {
      if (next.has(square)) continue;
      const from = [...spare].find(([, figure]) => figure.code === code);
      if (from) spare.delete(from[0]);
      const figure = from ? from[1] : { code, node: piece(code, "figure") };
      next.set(square, figure);
    }
    for (const figure of spare.values()) figure.node.remove();
    for (const [square, figure] of next) {
      figure.node.classList.remove("dragging");
      this.#put(figure.node, square);
      if (!figure.node.parentNode) this.figures.append(figure.node);
    }
    this.pieces = next;
  }

  #mark() {
    const { last, check, squares, tone } = this.view;
    const marks = [];
    const add = (square, name) => {
      const node = el("div", { class: `mark ${name}` });
      this.#put(node, square);
      marks.push(node);
    };
    for (const square of last ?? []) add(square, "last");
    if (check) add(check, "check");
    for (const square of squares) add(square, `focus ${tone}`);
    if (this.selected) {
      add(this.selected, "selected");
      for (const square of this.targets[this.selected] ?? []) {
        add(square, this.pieces.has(square) ? "target take" : "target");
      }
    }
    this.squares.replaceChildren(...marks);
  }

  #drawArrows() {
    this.drawing.replaceChildren(
      ...this.view.arrows
        .filter(([from, to]) => from !== to)
        .map(([from, to]) => svg("path", { class: this.view.tone, d: this.#arrow(from, to) })),
      ...this.drawn.map(([from, to]) => {
        if (from !== to) return svg("path", { class: "own", d: this.#arrow(from, to) });
        const [x, y] = this.#spot(from);
        return svg("circle", { class: "own", cx: x + 0.5, cy: y + 0.5, r: 0.45 });
      }),
    );
  }

  // Sits on the corner of the square, and stays inside the edge of the board.
  #drawStamp() {
    this.stamps.replaceChildren();
    const { mark } = this.view;
    if (!mark?.symbol) return;
    const [x, y] = this.#spot(mark.square);
    const node = stamp(mark.grade, mark.symbol);
    node.style.left = `${Math.min((x + 1) * 12.5 - 2.9, 94.6)}%`;
    node.style.top = `${Math.max(y * 12.5 - 2, 0.4)}%`;
    this.stamps.append(node);
  }

  #arrow(from, to) {
    const [x1, y1] = this.#spot(from).map((v) => v + 0.5);
    const [x2, y2] = this.#spot(to).map((v) => v + 0.5);
    const length = Math.hypot(x2 - x1, y2 - y1);
    const [ux, uy] = [(x2 - x1) / length, (y2 - y1) / length];
    // Points are given as distance along the arrow and distance to its side.
    const at = (along, aside) =>
      `${(x1 + ux * along - uy * aside).toFixed(3)} ${(y1 + uy * along + ux * aside).toFixed(3)}`;
    const neck = length - 0.42;
    return `M${at(0.3, 0.075)}L${at(neck, 0.075)}L${at(neck, 0.21)}L${at(length - 0.08, 0)}L${at(neck, -0.21)}L${at(neck, -0.075)}L${at(0.3, -0.075)}Z`;
  }

  #drawLetters() {
    const white = this.orientation === "white";
    const files = white ? [...FILES] : [...FILES].reverse();
    const ranks = white ? [8, 7, 6, 5, 4, 3, 2, 1] : [1, 2, 3, 4, 5, 6, 7, 8];
    this.letters.replaceChildren(
      ...ranks.map((r, i) => el("span", { class: i % 2 ? "rank on-dark" : "rank", style: `top:${i * 12.5}%` }, String(r))),
      ...files.map((f, i) => el("span", { class: i % 2 ? "file" : "file on-dark", style: `left:${i * 12.5}%` }, f)),
    );
  }

  // Moving pieces, by dragging or by clicking two squares

  #press(event) {
    if (this.picker || !this.view) return;
    const square = this.#squareAt(event);
    if (!square) return;
    if (event.button === 2) {
      if (this.edit) return this.edit.remove(square);
      this.sketching = square;
      return;
    }
    if (event.button !== 0) return;
    if (this.drawn.length) {
      this.drawn = [];
      this.#drawArrows();
    }
    if (this.edit?.holding()) return this.edit.place(square);
    if (this.selected && this.#canGo(this.selected, square)) {
      this.pressed = { square, completes: true };
      return;
    }
    const again = this.selected === square;
    this.selected = this.#canLeave(square) ? square : null;
    this.pressed = this.selected ? { square, again, x: event.clientX, y: event.clientY } : null;
    if (this.pressed) this.node.setPointerCapture(event.pointerId);
    this.#mark();
  }

  #drag(event) {
    const { pressed } = this;
    if (!pressed || pressed.completes) return;
    if (!pressed.moving && Math.hypot(event.clientX - pressed.x, event.clientY - pressed.y) < 5) return;
    pressed.moving = true;
    const { node } = this.pieces.get(pressed.square);
    const box = this.node.getBoundingClientRect();
    const size = box.width / 8;
    node.classList.add("dragging");
    node.style.transform = `translate(${event.clientX - box.left - size / 2}px, ${event.clientY - box.top - size / 2}px)`;
  }

  #canLeave(square) {
    return this.edit ? this.pieces.has(square) : Boolean(this.targets[square]);
  }

  #canGo(from, to) {
    return this.edit ? from !== to : Boolean(this.targets[from]?.includes(to));
  }

  // Drawing the same arrow or circle again takes it away.
  #sketch(from, to) {
    const same = ([a, b]) => a === from && b === to;
    this.drawn = this.drawn.some(same) ? this.drawn.filter((line) => !same(line)) : [...this.drawn, [from, to]];
    this.#drawArrows();
  }

  #release(event) {
    if (event.button === 2) {
      const [from, to] = [this.sketching, this.#squareAt(event)];
      this.sketching = null;
      if (from && to) this.#sketch(from, to);
      return;
    }
    const { pressed } = this;
    this.pressed = null;
    if (!pressed) return;
    const square = this.#squareAt(event);
    if (pressed.completes) {
      if (square === pressed.square) this.#try(this.selected, square);
    } else if (pressed.moving) {
      if (square && this.#canGo(pressed.square, square)) this.#try(pressed.square, square);
      else if (this.edit && !square) this.edit.remove(pressed.square);
      else this.#dropBack(pressed.square);
    } else if (pressed.again) {
      this.selected = null;
      this.#mark();
    }
  }

  #dropBack(square = this.pressed?.square) {
    this.pressed = null;
    const figure = square && this.pieces.get(square);
    if (!figure) return;
    figure.node.classList.remove("dragging");
    this.#put(figure.node, square);
  }

  #try(from, to) {
    if (this.edit) return this.edit.move(from, to);
    const { code } = this.pieces.get(from);
    if (code[1] === "P" && (to[1] === "8" || to[1] === "1")) this.#pickPromotion(from, to, code[0]);
    else this.#finish(from, to);
  }

  #finish(from, to, promotion = "") {
    const { fen } = this.view;
    const pieces = new Map([...this.pieces].map(([square, figure]) => [square, figure.code]));
    const code = pieces.get(from);
    pieces.delete(from);
    pieces.set(to, promotion ? code[0] + promotion.toUpperCase() : code);
    this.selected = null;
    this.targets = {};
    this.#place(pieces);
    this.view = { ...this.view, last: [from, to], squares: [], arrows: [], check: null, mark: null };
    this.#mark();
    this.#drawArrows();
    this.#drawStamp();
    this.onmove?.(from + to + promotion, fen);
  }

  #pickPromotion(from, to, color) {
    const [x, y] = this.#spot(to);
    const down = y === 0;
    this.picker = el(
      "div",
      { class: `picker ${down ? "down" : "up"}`, role: "group", "aria-label": "Promote to", style: `left:${x * 12.5}%` },
      PROMOTIONS.map(([letter, name]) =>
        button(piece(color + letter.toUpperCase()), () => {
          this.#closePicker();
          this.#finish(from, to, letter);
        }, { "aria-label": name }),
      ),
    );
    this.picker.addEventListener("pointerdown", (event) => event.stopPropagation());
    this.node.append(this.picker);
    this.picker.firstChild.focus();
    const cancel = (event) => {
      if (event.type === "keydown" && event.key !== "Escape") return;
      if (event.type === "keydown") event.stopPropagation();
      this.#closePicker();
      this.#dropBack(from);
    };
    this.stopPicking = new AbortController();
    const options = { signal: this.stopPicking.signal };
    setTimeout(() => document.addEventListener("pointerdown", cancel, options));
    this.picker.addEventListener("keydown", cancel, options);
  }

  #closePicker() {
    this.stopPicking?.abort();
    this.picker?.remove();
    this.picker = null;
  }
}

// The position in words, for screen readers.
function describe(pieces, fen) {
  const list = (color) =>
    [...pieces].filter(([, f]) => f.code[0] === color).map(([square, f]) => `${NAMES[f.code[1].toLowerCase()]} ${square}`).join(", ");
  const turn = fen.split(" ")[1] === "w" ? "White" : "Black";
  return `Chess board, ${turn} to move. White: ${list("w")}. Black: ${list("b")}.`;
}
