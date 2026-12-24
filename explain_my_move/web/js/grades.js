import { el } from "./dom.js";

// The marks chess players write next to moves on a score sheet. They are this
// app's signature: the same round stamp sits on the board, in the explanation
// and in the lists. The limits are the ones in scoring.py.
export const GRADES = [
  ["Brilliant", "!!", "Gives up material on purpose, and it works"],
  ["Great", "!", "The only good move, and not an obvious one"],
  ["Best", "", "The engine's choice, or just as strong"],
  ["Excellent", "", "Costs less than 2 points"],
  ["Good", "", "Costs 2 to 5 points"],
  ["Book", "", "A known opening move"],
  ["Forced", "", "The only legal move"],
  ["Inaccuracy", "?!", "Costs 5 to 10 points"],
  ["Mistake", "?", "Costs 10 to 15 points"],
  ["Blunder", "??", "Costs 15 points or more"],
];

export function stamp(grade, symbol) {
  return el("i", { class: `stamp s-${grade}`, "aria-hidden": "true" }, symbol);
}

export function badge(move) {
  return el("span", { class: `badge g-${move.grade}` }, move.symbol && stamp(move.grade, move.symbol), move.grade);
}
