import { get, remove } from "./api.js";
import { accuracy, button, day, el, plural } from "./dom.js";

export async function gamesPage(app) {
  const queue = el("section", { class: "queue", "aria-live": "polite" });
  const list = el("section", {});
  let left = false;

  const draw = async () => {
    const { games } = await get("/api/games");
    if (!games.length) {
      list.replaceChildren(el("div", { class: "empty" }, el("h1", {}, "No games yet"),
        el("p", {}, "Games you review are kept here, on this computer."), el("a", { class: "button primary", href: "#/new" }, "Review a game")));
      return;
    }
    list.replaceChildren(
      el("h1", {}, plural(games.length, "reviewed game")),
      el("ul", { class: "game-list" }, games.map((game) => {
        const own = game.side ? game[`${game.side}_accuracy`] : null;
        const facts = [day(game.played), game.opening, `${plural(Math.ceil(game.plies / 2), "move")}`, plural(game.blunders, "blunder")];
        return el("li", {}, el("a", { href: `#/game/${game.id}` },
          el("span", { class: "players" }, player(game, "white"), " against ", player(game, "black")),
          el("span", { class: "result" }, game.result.replace("1/2-1/2", "½-½")),
          el("span", { class: "detail" }, facts.filter(Boolean).join(" · ")),
          el("span", { class: "score" }, own === null ? `${accuracy(game.white_accuracy)} / ${accuracy(game.black_accuracy)}` : accuracy(own), el("small", {}, "accuracy"))));
      })),
    );
  };

  // Shows reviews that are still running, and refreshes the list as they finish.
  const watch = async () => {
    let waiting = -1;
    while (!left) {
      const { jobs } = await get("/api/state");
      if (left) return;
      if (waiting !== -1 && jobs.length < waiting) {
        await draw();
        await app.refresh();
      }
      waiting = jobs.length;
      queue.hidden = !jobs.length;
      queue.replaceChildren(...jobs.map((job) => el("div", { class: "progress" },
        el("span", {}, job.title), el("progress", { max: job.total || 1, value: job.done, "aria-label": `Reviewing ${job.title}` }),
        button("Stop", () => remove(`/api/jobs/${job.id}`).catch((error) => app.fail(error)), { class: "quiet" }))));
      if (!jobs.length) return;
      await new Promise((resolve) => setTimeout(resolve, 500));
    }
  };

  await draw();
  watch().catch((error) => app.fail(error));
  return { node: el("div", { class: "games" }, queue, list), leave: () => (left = true) };
}

function player(game, side) {
  return el("b", { class: game.side === side ? "me" : "" }, game[side]);
}
