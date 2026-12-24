import { button, choice, accuracy, copy, el, moveName, plural } from "./dom.js";
import { GRADES, badge } from "./grades.js";

const PHASES = ["Opening", "Middlegame", "Endgame"];

// What the review page shows before the first move: how the game went.
export function summaryCard(page, actions) {
  const { summary, headers, mine, moves } = page;
  const column = (side) =>
    el("div", { class: `column ${mine === side ? "mine" : ""}` },
      el("h3", {}, el("i", { class: `disc ${side}` }), headers[side === "white" ? "White" : "Black"] ?? "?"),
      el("p", { class: "big" }, accuracy(summary[side].accuracy), el("small", {}, "accuracy")));
  const used = GRADES.filter(([grade]) => summary.white.grades[grade] || summary.black.grades[grade]);
  const phases = PHASES.filter((phase) => summary.white.phases[phase] || summary.black.phases[phase]);
  const row = (label, white, black) => el("tr", {}, el("td", {}, white), el("th", { scope: "row" }, label), el("td", {}, black));
  const share = (side, phase) => {
    const value = summary[side].phases[phase];
    return value == null ? el("span", { class: "none" }, "None") : accuracy(value);
  };
  const count = (side, grade) => {
    const n = summary[side].grades[grade] ?? 0;
    return el("span", { class: n ? "" : "none" }, String(n));
  };
  return el("article", { class: "card overview" },
    summary.opening && el("p", { class: "tag" }, `${summary.opening[0]} ${summary.opening[1]}`),
    el("p", { class: "story" }, summary.story),
    el("div", { class: "columns" }, column("white"), column("black")),
    summary.key_plies.length > 0 && el("section", {},
      el("h3", {}, "Key moments"),
      el("ul", { class: "key-moments" }, summary.key_plies.map((ply) => {
        const move = moves[ply - 1];
        return el("li", {}, button([el("b", {}, moveName(move)), badge(move), el("span", {}, move.explanation.points[0]?.label)], () => page.go(ply)));
      }))),
    actions.practise && el("div", { class: "actions" }, actions.practise),
    el("table", {},
      el("thead", {}, el("tr", {}, el("th", { scope: "col" }, "White"), el("th", { scope: "col" }, "Moves"), el("th", { scope: "col" }, "Black"))),
      el("tbody", {}, used.map(([grade, symbol]) => row(badge({ grade, symbol }), count("white", grade), count("black", grade)))),
      el("thead", {}, el("tr", {}, el("th"), el("th", { scope: "col" }, "Accuracy by phase"), el("th"))),
      el("tbody", {}, phases.map((phase) => row(phase, share("white", phase), share("black", phase))))),
    el("div", { class: "whose" }, el("span", {}, "You played"),
      choice("Which side were you?", [["white", "White"], ["black", "Black"], ["", "Neither"]], mine ?? "", (side) => actions.setSide(side || null))),
    el("div", { class: "actions" },
      el("a", { class: "button", href: `/api/games/${page.id}/pgn`, download: "", title: "The game with every grade and comment, for use in other chess programs" }, "Save as PGN"),
      button("Copy PGN", (event) => copy(page.pgn, event.currentTarget)),
      deleteButton(actions.remove)));
}

export function practiseLink(id, count) {
  return el("a", { class: "button primary", href: `#/practice/${id}` }, `Practise ${plural(count, "mistake")} from this game`);
}

function deleteButton(remove) {
  const node = button("Delete game", () => {
    if (node.classList.contains("sure")) return remove();
    node.classList.add("sure");
    node.textContent = "Really delete it?";
  }, { class: "quiet" });
  return node;
}
