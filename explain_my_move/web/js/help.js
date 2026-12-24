import { button, el } from "./dom.js";
import { GRADES, badge } from "./grades.js";

const KEYS = [
  [["Left", "Right"], "One move back or forward"],
  [["Home", "End"], "First or last position"],
  [["Space"], "Play the game move by move, or pause"],
  [["N", "P"], "Next or previous key moment"],
  [["B"], "Best moves in this position"],
  [["F"], "Turn the board around"],
  [["Esc"], "Back to the game after trying a move"],
  [["H"], "Hint, in Practice"],
  [["?"], "This help"],
];

export function helpPanel(close) {
  return el("div", {},
    el("h2", { tabindex: "-1" }, "Help"),
    el("h3", {}, "What the grades mean"),
    el("table", { class: "grades" }, el("tbody", {}, GRADES.map(([grade, symbol, meaning]) =>
      el("tr", {}, el("th", { scope: "row" }, badge({ grade, symbol })), el("td", {}, meaning))))),
    el("p", { class: "standing" }, "Points are percentage points of your winning chances. Missing or allowing a forced checkmate counts as a blunder, or as less when the game was already decided."),
    el("h3", {}, "On the board"),
    el("p", { class: "standing" }, "Play any move to ask about it. Point at a sentence to see on the board what it is about. Hold the right mouse button to draw arrows, or right click a square to circle it."),
    el("h3", {}, "Keys"),
    el("table", { class: "keys" }, el("tbody", {}, KEYS.map(([keys, does]) =>
      el("tr", {}, el("th", { scope: "row" }, keys.map((key) => [el("kbd", {}, key), " "])), el("td", {}, does))))),
    el("div", { class: "actions" }, button("Close", close, { class: "primary" })));
}
