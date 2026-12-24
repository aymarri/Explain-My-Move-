import { follow, get, post } from "./api.js";
import { button, el } from "./dom.js";
import { gamesPage } from "./games.js";
import { insightsPage } from "./insights.js";
import { newPage } from "./new.js";
import { PracticePage } from "./practice.js";
import { ReviewPage } from "./review.js";
import { settingsForm } from "./settings.js";

const $ = (id) => document.getElementById(id);

// What every page shares: the settings, error messages and moving between pages.
const app = {
  settings: null,
  engine: null,
  page: null,

  async refresh() {
    this.take(await get("/api/state"));
  },

  take(state) {
    this.settings = state.settings;
    this.engine = state.engine;
    this.practice = state.practice;
    document.documentElement.dataset.theme = state.settings.theme;
    $("due").textContent = state.practice.due;
    $("due").hidden = !state.practice.due;
    drawSetup();
  },

  async save(changes) {
    this.take(await post("/api/settings", changes));
  },

  async setLevel(level) {
    try {
      await this.save({ level });
      this.page?.redraw?.();
    } catch (error) {
      this.fail(error);
    }
  },

  fail(error) {
    if (!(error instanceof Error)) return;
    if (error.engineMissing) this.refresh();
    const notice = $("notice");
    notice.replaceChildren(el("p", {}, error.message), button("Dismiss", () => (notice.hidden = true), { class: "quiet" }));
    notice.hidden = false;
  },

  // Starts a review and opens it straight away.
  async review(pgn, side) {
    const started = await post("/api/review", { pgn, side });
    this.running = started;
    location.hash = `#/review/${started.job.id}`;
  },
};

// Offers the one-time Stockfish download until an engine is available.
function drawSetup() {
  const box = $("setup");
  if (app.engine.ready || box.dataset.busy) {
    if (app.engine.ready) box.hidden = true;
    return;
  }
  const status = el("p", {}, "Explain My Move uses Stockfish, a free chess engine, to judge moves. It needs to be downloaded once (about 80 MB).");
  const bar = el("progress", { max: 100, value: 0, hidden: true, "aria-label": "Download progress" });
  const start = button("Download Stockfish", async () => {
    start.disabled = true;
    bar.hidden = false;
    box.dataset.busy = "yes";
    try {
      const job = await follow((await post("/api/engine/install")).id, (update) => {
        bar.max = update.total || 100;
        bar.value = update.done;
      });
      if (job.status !== "done") throw new Error(job.error ?? "The download was stopped.");
    } catch (error) {
      app.fail(error);
    }
    delete box.dataset.busy;
    await app.refresh();
  }, { class: "primary" });
  box.replaceChildren(el("div", {}, el("h2", {}, "One thing to set up"), status, bar), start);
  box.hidden = false;
}

// Pages. Each returns { node, leave?, keydown?, redraw? }.
const pages = {
  new: () => newPage(app),
  games: () => gamesPage(app),
  insights: () => insightsPage(app),
  async practice() {
    const page = new PracticePage(app);
    await page.next();
    return page;
  },
  async game(id, ply) {
    const page = new ReviewPage(app);
    await page.openSaved(Number(id), Number(ply) || 0);
    return page;
  },
  async review(id) {
    if (app.running?.job.id !== Number(id)) return pages.games();
    const page = new ReviewPage(app);
    page.openRunning(app.running).catch((error) => app.fail(error));
    app.running = null;
    return page;
  },
  async position(fen) {
    const page = new ReviewPage(app);
    page.openPosition(fen ? decodeURIComponent(fen) : "");
    return page;
  },
};

let visit = 0;

async function show() {
  const mine = ++visit;
  const [name, ...rest] = location.hash.replace(/^#\/?/, "").split("/");
  const open = pages[name] ?? pages.new;
  $("notice").hidden = true;
  app.page?.leave?.();
  let page;
  try {
    page = await open(...rest);
  } catch (error) {
    app.fail(error);
    page = { node: el("p", { class: "empty" }, "This page could not be opened.") };
  }
  if (mine !== visit) return page.leave?.();
  app.page = page;
  $("main").replaceChildren(page.node);
  const section = { game: "games", review: "games", position: "new" }[name] ?? (pages[name] ? name : "new");
  for (const link of document.querySelectorAll("[data-page]")) {
    if (link.dataset.page === section) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
}

// Clicking a link to another page starts at its top. Stepping through a game
// only replaces the address, so it does not come through here.
window.addEventListener("hashchange", () => {
  window.scrollTo(0, 0);
  show();
});

document.addEventListener("keydown", (event) => {
  if (event.ctrlKey || event.metaKey || event.altKey || $("settings").open) return;
  if (event.target.closest?.("input, textarea, select, .picker")) return;
  app.page?.keydown?.(event);
});

$("open-settings").addEventListener("click", () => {
  $("settings").replaceChildren(settingsForm(app, () => $("settings").close()));
  $("settings").showModal();
});

// Lets the server know the page is open, so it can stop when it is closed.
new EventSource("/api/alive");

try {
  await app.refresh();
  await show();
} catch (error) {
  app.fail(error);
}
