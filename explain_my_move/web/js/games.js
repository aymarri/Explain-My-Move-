import { get, remove } from "./api.js";
import { accuracy, button, choice, day, el, plural, result } from "./dom.js";

const SHOWN = 60; // rows drawn at once, so a long list stays quick

export async function gamesPage(app) {
  const queue = el("section", { class: "queue", "aria-live": "polite" });
  const list = el("section", {});
  let games = [];
  let left = false;
  let which = "all";
  let shown = SHOWN;

  const search = el("input", { type: "text", id: "search", placeholder: "Search by player or opening", "aria-label": "Search your games", autocomplete: "off", spellcheck: "false", oninput: () => { shown = SHOWN; drawRows(); } });
  const rows = el("ul", { class: "game-list" });
  const note = el("p", { class: "standing found-none", role: "status" });
  const more = button("Show more", () => { shown += SHOWN; drawRows(); });

  const load = async () => {
    ({ games } = await get("/api/games"));
    if (left) return;
    if (!games.length) {
      list.replaceChildren(el("div", { class: "empty" }, el("h1", {}, "No games yet"),
        el("p", {}, "Games you review are kept here, on this computer."),
        el("div", { class: "actions" }, el("a", { class: "button primary", href: "#/new" }, "Review a game"))));
      return;
    }
    if (!rows.isConnected) {
      list.replaceChildren(
        el("div", { class: "page-head" }, el("h1", {}, "My games"),
          el("a", { class: "button", href: "/api/games/pgn", download: "", title: "Every reviewed game with its comments, in one file" }, "Save all as PGN")),
        el("div", { class: "filters" }, search,
          choice("Which games", [["all", "All"], ["win", "Won"], ["draw", "Drawn"], ["loss", "Lost"]], which, (value) => { which = value; shown = SHOWN; drawRows(); })),
        rows, note, more);
    }
    drawRows();
  };

  const drawRows = () => {
    const words = search.value.toLowerCase().split(/\s+/).filter(Boolean);
    const found = games.filter((game) => {
      const text = `${game.white} ${game.black} ${game.opening ?? ""} ${game.played}`.toLowerCase();
      return words.every((word) => text.includes(word)) && (which === "all" || outcome(game) === which);
    });
    rows.replaceChildren(...found.slice(0, shown).map(row));
    rows.hidden = !found.length;
    more.hidden = found.length <= shown;
    const all = found.length === games.length;
    note.textContent = found.length ? (all ? plural(games.length, "game") : `${found.length} of ${plural(games.length, "game")}`) : "No game matches. Won, drawn and lost only count games where you said which side you played.";
  };

  // Shows reviews that are still running, and refreshes the list as they finish.
  const watch = async () => {
    let waiting = -1;
    while (!left) {
      const jobs = (await get("/api/state")).jobs.filter((job) => job.kind === "review");
      if (left) return;
      if (waiting !== -1 && jobs.length < waiting) {
        await load();
        await app.refresh();
      }
      waiting = jobs.length;
      queue.hidden = !jobs.length;
      queue.replaceChildren(...jobs.map((job) => el("div", { class: "progress" },
        el("a", { href: `#/review/${job.id}` }, job.title),
        el("progress", { max: job.total || 1, value: job.done, "aria-label": `Reviewing ${job.title}` }),
        button("Stop", () => remove(`/api/jobs/${job.id}`).catch((error) => app.fail(error)), { class: "quiet" }))));
      if (!jobs.length) return;
      await new Promise((resolve) => setTimeout(resolve, 500));
    }
  };

  await load();
  watch().catch((error) => app.fail(error));
  return { node: el("div", { class: "games" }, queue, list), leave: () => (left = true) };
}

function row(game) {
  const own = game.side ? game[`${game.side}_accuracy`] : null;
  const facts = [day(game.played), game.opening, plural(Math.ceil(game.plies / 2), "move"), plural(game.blunders, "blunder")];
  return el("li", {}, el("a", { href: `#/game/${game.id}` },
    el("span", { class: "players" }, player(game, "white"), " against ", player(game, "black")),
    el("span", { class: "result" }, result(game.result)),
    el("span", { class: "detail" }, facts.filter(Boolean).join(" · ")),
    el("span", { class: "score" }, own === null ? `${accuracy(game.white_accuracy)} / ${accuracy(game.black_accuracy)}` : accuracy(own), el("small", {}, "accuracy"))));
}

function outcome(game) {
  if (!game.side) return null;
  if (game.result === "1/2-1/2") return "draw";
  if (!["1-0", "0-1"].includes(game.result)) return null;
  return (game.result === "1-0") === (game.side === "white") ? "win" : "loss";
}

function player(game, side) {
  return el("b", { class: game.side === side ? "me" : "" }, game[side]);
}
