import { el, svg } from "./dom.js";

// Every move gets a mark: the same round icon sits on the board, in the
// explanation and in the lists. They use the signs and colours most players know
// from Chess.com, drawn for this app in marks.svg. The limits are in scoring.py.
export const GRADES = [
  ["Brilliant", "A sacrifice that works, when you were not winning anyway"],
  ["Great", "The only good move, and not an obvious one"],
  ["Best", "The engine's choice"],
  ["Excellent", "Costs less than 2 points"],
  ["Good", "Costs 2 to 5 points"],
  ["Tricky", "Not the best, but only one reply is good, and it is hard to find"],
  ["Theory", "A known opening move"],
  ["Forced", "The only legal move"],
  ["Inaccuracy", "Costs 5 to 10 points"],
  ["Mistake", "Costs 10 to 20 points"],
  ["Miss", "Lets a chance go: the opponent's mistake, or a forced checkmate"],
  ["Blunder", "Costs 20 points or more"],
];

// The ones worth a second look. The others only show on the board and the card.
const NOTABLE = new Set(["Brilliant", "Great", "Tricky", "Mistake", "Miss", "Blunder"]);
const LISTED = new Set([...NOTABLE, "Theory", "Inaccuracy"]);

export const isNotable = (move) => NOTABLE.has(move.grade);
export const isListed = (move) => LISTED.has(move.grade);

export function stamp(grade) {
  return svg("svg", { class: "stamp", "aria-hidden": "true" }, svg("use", { href: `/web/marks.svg#${grade}` }));
}

export function badge(grade) {
  return el("span", { class: `badge g-${grade}` }, stamp(grade), grade);
}
