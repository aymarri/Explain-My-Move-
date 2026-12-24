import { ApiError, legal } from "./api.js";
import { Board, isFen, readFen } from "./board.js";
import { button, choice, el, piece } from "./dom.js";

const START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";
const PIECES = [["K", "king"], ["Q", "queen"], ["R", "rook"], ["B", "bishop"], ["N", "knight"], ["P", "pawn"]];
// Castling is only possible while king and rook are on their first squares.
const CASTLING = [
  ["K", "White castles short", "e1", "h1", "w"], ["Q", "White castles long", "e1", "a1", "w"],
  ["k", "Black castles short", "e8", "h8", "b"], ["q", "Black castles long", "e8", "a8", "b"],
];

// The position editor: put pieces on a board, then ask about the position.
export function setupPage(app, fen) {
  let pieces;
  let turn;
  let castling;
  let held = null; // the piece that a click puts down, "none" to clear, or null to move pieces

  const board = new Board({
    edit: {
      holding: () => held !== null,
      place: (square) => {
        if (held === "none" || pieces.get(square) === held) pieces.delete(square);
        else pieces.set(square, held);
        draw();
      },
      move: (from, to) => {
        pieces.set(to, pieces.get(from));
        pieces.delete(from);
        draw();
      },
      remove: (square) => {
        pieces.delete(square);
        draw();
      },
    },
  });
  const problem = el("p", { class: "error", role: "alert" });
  const text = el("input", {
    id: "fen", type: "text", autocomplete: "off", spellcheck: "false",
    oninput: () => {
      if (isFen(text.value)) read(text.value, true);
    },
  });
  const sides = el("div");
  const rights = el("div", { class: "rights" });
  const palette = el("div", { class: "palette", role: "group", "aria-label": "Pieces" });

  function read(position, typed = false) {
    const parts = position.trim().split(/\s+/);
    pieces = readFen(position);
    turn = parts[1] === "b" ? "b" : "w";
    castling = new Set(parts[2] ?? "KQkq");
    draw(typed);
  }

  function possible([, , king, rook, color]) {
    return pieces.get(king) === `${color}K` && pieces.get(rook) === `${color}R`;
  }

  function write() {
    const rows = [];
    for (let rank = 8; rank >= 1; rank -= 1) {
      let row = "";
      let gap = 0;
      for (const file of "abcdefgh") {
        const code = pieces.get(file + rank);
        if (!code) {
          gap += 1;
          continue;
        }
        row += (gap || "") + (code[0] === "w" ? code[1] : code[1].toLowerCase());
        gap = 0;
      }
      rows.push(row + (gap || ""));
    }
    const allowed = CASTLING.filter((c) => castling.has(c[0]) && possible(c)).map((c) => c[0]).join("");
    return `${rows.join("/")} ${turn} ${allowed || "-"} - 0 1`;
  }

  function draw(typed = false) {
    const position = write();
    board.show({ fen: position });
    if (!typed) text.value = position;
    problem.textContent = "";
    sides.replaceChildren(choice("Side to move", [["w", "White"], ["b", "Black"]], turn, (side) => {
      turn = side;
      draw();
    }));
    rights.replaceChildren(...CASTLING.map((c) => {
      const box = el("input", {
        type: "checkbox", checked: castling.has(c[0]) && possible(c), disabled: !possible(c),
        onchange: () => {
          if (box.checked) castling.add(c[0]);
          else castling.delete(c[0]);
          text.value = write();
        },
      });
      return el("label", { class: "check" }, box, c[1]);
    }));
  }

  function drawPalette() {
    const tool = (value, label, content) =>
      button(content, () => {
        held = held === value ? null : value;
        drawPalette();
      }, { "aria-label": label, title: label, "aria-pressed": String(held === value) });
    palette.replaceChildren(
      ...["w", "b"].map((color) => el("div", {}, PIECES.map(([code, name]) =>
        tool(color + code, `${color === "w" ? "White" : "Black"} ${name}`, piece(color + code))))),
      el("div", {}, tool("none", "Take pieces away", "Erase"),
        button("Empty board", () => read(`8/8/8/8/8/8/8/8 ${turn} - - 0 1`)),
        button("Starting position", () => read(START))),
    );
    board.node.classList.toggle("placing", held !== null);
  }

  const form = el("form", {
    class: "card setup",
    onsubmit: async (event) => {
      event.preventDefault();
      if (!isFen(text.value)) return void (problem.textContent = "That is not a valid FEN.");
      const position = text.value.trim();
      try {
        await legal(position);
        // Going back then finds the position as it was left.
        history.replaceState(null, "", `#/setup/${encodeURIComponent(position)}`);
        location.hash = `#/position/${encodeURIComponent(position)}`;
      } catch (error) {
        if (error instanceof ApiError) problem.textContent = error.message;
        else app.fail(error);
      }
    },
  },
  el("h1", {}, "Set up a position"),
  el("p", { class: "standing" }, "Pick a piece and click squares to put it there. With no piece picked, drag the ones on the board. A right click takes a piece away."),
  palette,
  el("div", { class: "field" }, el("span", {}, "Side to move"), sides),
  el("div", { class: "field" }, el("span", {}, "Castling"), rights),
  el("div", { class: "field" }, el("label", { for: "fen" }, "Position as FEN"), text),
  problem,
  el("div", { class: "actions" }, el("button", { type: "submit", class: "primary" }, "Ask about this position"),
    button("Flip", () => board.turn(board.orientation === "white" ? "black" : "white"))));

  read(fen && isFen(fen) ? fen : START);
  drawPalette();
  return {
    node: el("div", { class: "review practice" },
      el("section", { class: "table", "aria-label": "Board" }, el("div", { class: "board-row" }, board.node)), form),
    keydown: (event) => {
      if (event.key !== "Escape" || held === null) return;
      held = null;
      drawPalette();
    },
  };
}
