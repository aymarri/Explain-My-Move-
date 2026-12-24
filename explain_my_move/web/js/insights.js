import { get } from "./api.js";
import { accuracy, day, el, moveName, plural, result, svg } from "./dom.js";

export async function insightsPage() {
  const data = await get("/api/insights");
  if (!data.games) {
    return {
      node: el("div", { class: "empty" },
        el("h1", {}, "No insights yet"),
        el("p", {}, data.saved
          ? "Open one of your games and say which side you played, or add your player names in Settings."
          : "Review a few of your own games to see which habits cost you the most."),
        el("div", { class: "actions" }, el("a", { class: "button primary", href: data.saved ? "#/games" : "#/new" }, data.saved ? "Go to my games" : "Review a game"))),
    };
  }
  const { score } = data;
  const top = data.habits[0];
  return {
    node: el("div", { class: "insights" },
      el("header", {},
        el("h1", {}, top ? `Work on this first: ${top.name.charAt(0).toLowerCase()}${top.name.slice(1)}` : "No weak spots found yet"),
        el("p", {}, `Based on ${plural(data.games, "game")} and ${plural(data.moves, "move")} of yours.`,
          data.games < 5 && " Add more games for a fairer picture.")),
      el("div", { class: "tiles" },
        tile(accuracy(data.accuracy), "Average accuracy"),
        data.sides.white !== null && tile(accuracy(data.sides.white), "Accuracy as White"),
        data.sides.black !== null && tile(accuracy(data.sides.black), "Accuracy as Black"),
        tile(`${score.won ?? 0} / ${score.drawn ?? 0} / ${score.lost ?? 0}`, "Won / drawn / lost")),
      data.habits.length > 0 && habits(data.habits),
      el("div", { class: "pair" }, trend(data.trend), phases(data.phases)),
      data.clock && time(data.clock),
      openings(data.openings)),
  };
}

function tile(value, label) {
  return el("div", { class: "tile" }, el("strong", {}, String(value)), el("span", {}, label));
}

function habits(list) {
  return el("section", { class: "card" },
    el("h2", {}, "Where your winning chances go"),
    el("p", { class: "standing" }, "Each bar is the share of everything you lost through weak moves."),
    el("ol", { class: "habits" }, list.map((habit) =>
      el("li", {},
        el("div", { class: "habit-head" }, el("h3", {}, habit.name), el("b", {}, `${habit.share}%`)),
        el("div", { class: "bar" }, el("i", { style: `width:${Math.max(1, habit.share)}%` })),
        el("p", {}, habit.tip),
        el("p", { class: "examples" }, el("span", {}, `${plural(habit.count, "time")} in ${plural(habit.games, "game")}`), habit.examples.map((x) => [
          el("a", { href: `#/game/${x.game_id}/${x.ply}` }, `${moveName({ ...x, color: x.side })} against ${x.opponent}`), " "]))))));
}

function phases(data) {
  const names = ["Opening", "Middlegame", "Endgame"].filter((name) => data[name]);
  return el("section", { class: "card" },
    el("h2", {}, "Accuracy by phase"),
    el("ul", { class: "phases" }, names.map((name) =>
      el("li", {},
        el("div", { class: "habit-head" }, el("h3", {}, name, " ", el("small", {}, plural(data[name].moves, "move"))), el("b", {}, accuracy(data[name].accuracy))),
        el("div", { class: "bar" }, el("i", { style: `width:${data[name].accuracy}%` }))))));
}

// How the moves hold up as the clock runs down. Only for games with clock times.
function time(data) {
  const head = ["Time left", "Moves", "Accuracy", "Mistakes and blunders"];
  const per = (group) => `${group.serious} (${group.serious ? `1 in ${Math.round(group.moves / group.serious)} moves` : "none"})`;
  return el("section", { class: "card" },
    el("h2", {}, "Your moves against the clock"),
    data.mistakes > 0 && el("p", { class: "standing" }, hurry(data)),
    el("div", { class: "scroll" }, el("table", {},
      el("thead", {}, el("tr", {}, head.map((h) => el("th", { scope: "col" }, h)))),
      el("tbody", {}, data.groups.map((group) => el("tr", {},
        el("th", { scope: "row" }, group.name), el("td", {}, String(group.moves)), el("td", {}, accuracy(group.accuracy)), el("td", {}, per(group))))))));
}

function hurry({ mistakes, rushed }) {
  if (!rushed) return "None of your mistakes and blunders were played in a rush.";
  const which = mistakes === 1 ? "Your one mistake was" : `${rushed} of your ${mistakes} mistakes and blunders ${rushed === 1 ? "was" : "were"}`;
  return `${which} played almost at once, with more than a quarter of the time left. There was time to look again.`;
}

// Accuracy over time. Every point is a link to its game.
function trend(games) {
  const known = games.filter((g) => g.accuracy !== null);
  const card = el("section", { class: "card trend" }, el("h2", {}, "Accuracy over time"));
  if (known.length < 2) {
    card.append(el("p", { class: "standing" }, "This appears once you have reviewed two games."));
    return card;
  }
  const low = Math.max(0, Math.floor((Math.min(...known.map((g) => g.accuracy)) - 5) / 10) * 10);
  const x = (i) => (i / (known.length - 1)) * 100;
  const y = (value) => ((100 - value) / (100 - low)) * 100;
  const grid = [];
  for (let value = low; value <= 100; value += (100 - low) / 2) grid.push(value);
  const tip = el("div", { class: "tip", hidden: true });
  const show = (game, i) => {
    tip.replaceChildren(el("strong", {}, accuracy(game.accuracy)), `against ${game.opponent}, ${result(game.result)}`, el("br"), day(game.played));
    tip.style.left = `${x(i)}%`;
    tip.style.translate = x(i) > 70 ? "-100%" : x(i) > 30 ? "-50%" : "0";
    tip.hidden = false;
  };
  const hide = () => (tip.hidden = true);
  card.append(
    el("div", { class: "trend-plot" },
      grid.map((value) => el("span", { class: "grid", style: `top:${y(value)}%` }, String(Math.round(value)))),
      svg("svg", { viewBox: "0 0 100 100", preserveAspectRatio: "none", "aria-hidden": "true" },
        svg("polyline", { points: known.map((g, i) => `${x(i)},${y(g.accuracy)}`).join(" ") })),
      known.map((game, i) => el("a", {
        href: `#/game/${game.id}`, class: "dot", style: `left:${x(i)}%;top:${y(game.accuracy)}%`,
        "aria-label": `${accuracy(game.accuracy)} against ${game.opponent}, ${day(game.played)}`,
        onpointerenter: () => show(game, i), onpointerleave: hide, onfocus: () => show(game, i), onblur: hide,
      })),
      tip),
    el("p", { class: "ends" }, el("span", {}, day(known[0].played)), el("span", {}, day(known.at(-1).played))));
  return card;
}

function openings(list) {
  if (!list.length) return null;
  const head = ["Opening", "Side", "Games", "Points won", "Accuracy"];
  return el("section", { class: "card" },
    el("h2", {}, "Your openings"),
    el("div", { class: "scroll" }, el("table", {},
      el("thead", {}, el("tr", {}, head.map((h) => el("th", { scope: "col" }, h)))),
      el("tbody", {}, list.map((o) => el("tr", {},
        el("th", { scope: "row" }, o.name), el("td", {}, o.side === "white" ? "White" : "Black"), el("td", {}, String(o.games)),
        el("td", {}, o.score === null ? "None" : `${o.score}%`), el("td", {}, accuracy(o.accuracy))))))));
}
