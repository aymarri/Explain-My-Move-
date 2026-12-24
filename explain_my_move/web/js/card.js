import { button, choice, clock, copy, duration, el, moveName } from "./dom.js";
import { badge } from "./grades.js";

const LEVELS = [["beginner", "Beginner"], ["intermediate", "Intermediate"]];

export function levelChoice(app) {
  return choice("Wording", LEVELS, app.settings.level, (level) => app.setLevel(level));
}

export function copyPosition(fen) {
  return button("Copy position", (event) => copy(fen, event.currentTarget), { class: "quiet", title: "Copies the position as FEN, for use in other chess programs" });
}

// The explanation of one move. `hooks` connects it to the board:
//   peek(point, place)  show what a sentence is about ("after", "before" or "better")
//   unpeek()            go back
//   play(fen, moves, i) step into a line at move i
export function moveCard(app, move, hooks, { tag = null } = {}) {
  const { level } = app.settings;
  const said = move.explanation;
  const shows = (point, place) => ({
    tabindex: "0",
    onpointerenter: () => hooks.peek(point, place),
    onpointerleave: () => hooks.unpeek(),
    onfocus: () => hooks.peek(point, place),
    onblur: () => hooks.unpeek(),
  });
  // A missed chance is about the position before the move.
  const place = (point) => (point.kind.startsWith("misses_") ? "before" : "after");

  const card = el(
    "article",
    { class: `card move-card ${move.bad ? "bad" : ""}`, "aria-live": "polite" },
    tag && el("p", { class: "tag" }, tag),
    el("header", {}, el("h2", {}, moveName(move)), badge(move.grade)),
    move.grade === "Theory" && move.opening && el("p", { class: "opening" }, move.opening[1]),
    el("p", { class: "standing" }, standing(move)),
    move.clock?.spent != null &&
      el("p", { class: "standing" }, `Took ${duration(move.clock.spent)}, with ${clock(move.clock.left)} left on the clock.`),
    el(
      "ul",
      { class: "points" },
      said.points.map((point) =>
        el("li", { class: point.tone, ...shows(point, place(point)) }, point.text[level]),
      ),
    ),
  );
  if (said.better_move) {
    card.append(
      el(
        "section",
        { class: "better" },
        el("h3", {}, move.bad ? "Better was " : "Even better was ", el("b", {}, said.better_move)),
        said.better_points.length > 0 &&
          el("ul", { class: "points" }, said.better_points.map((point) =>
            el("li", { class: "good", ...shows(point, "better") }, point.text[level]))),
        line(move.fen_before, said.better_line, hooks),
      ),
    );
  }
  if (move.bad && said.reply_line.length) {
    card.append(
      el(
        "section",
        { class: "reply" },
        el("h3", {}, "What could happen next"),
        line(move.fen_after, said.reply_line, hooks),
      ),
    );
  }
  return card;
}

function standing(move) {
  const words = `${move.score.words}.`;
  if (!move.bad && move.grade !== "Tricky") return words;
  const own = (score) => Math.round(move.color === "white" ? score.win : 100 - score.win);
  const [before, after] = [own(move.best_score), own(move.score)];
  const side = move.color === "white" ? "White" : "Black";
  if (before <= after) return words;
  return `${words} ${side}'s winning chances went from ${before}% to ${after}%.`;
}

// Moves that can be clicked to play the line through on the board.
function line(fen, sans, hooks) {
  const whiteFirst = fen.split(" ")[1] === "w";
  let number = Number(fen.split(" ")[5]);
  let white = whiteFirst;
  return el(
    "p",
    { class: "line" },
    sans.map((san, i) => {
      const prefix = white ? `${number}.` : i === 0 ? `${number}...` : "";
      if (!white) number += 1;
      white = !white;
      return [button(`${prefix}${san}`, () => hooks.play(fen, sans, i)), " "];
    }),
  );
}

// The engine's candidate moves, each with its main reason.
export function ideasCard(app, data, hooks) {
  const { level } = app.settings;
  const chance = (score) => `${Math.round(data.turn === "white" ? score.win : 100 - score.win)}% winning chances`;
  return el(
    "article",
    { class: "card ideas" },
    el("header", {}, el("h2", {}, "Best moves here"), button("Close", hooks.close, { class: "quiet" })),
    el("p", { class: "standing" }, `${data.score.words}.`),
    data.ideas.length === 0 && el("p", {}, "The game is over in this position."),
    el(
      "ol",
      {},
      data.ideas.map((idea) =>
        el(
          "li",
          {},
          button([el("b", {}, idea.san), el("span", { class: "score" }, chance(idea.score))], () => hooks.pick(idea.uci), {
            class: "idea",
            onpointerenter: () => hooks.hover(idea),
            onpointerleave: hooks.leave,
            onfocus: () => hooks.hover(idea),
            onblur: hooks.leave,
          }),
          el("p", {}, idea.points[0]?.text[level]),
        ),
      ),
    ),
  );
}
