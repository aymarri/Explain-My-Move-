import { follow, get, post } from "./api.js";
import { isFen } from "./board.js";
import { button, el, fileText, plural } from "./dom.js";
import { gamesPage } from "./games.js";
import { helpPanel } from "./help.js";
import { insightsPage } from "./insights.js";
import { newPage } from "./new.js";
import { PracticePage } from "./practice.js";
import { ReviewPage } from "./review.js";
import { settingsPanel } from "./settings.js";
import { setupPage } from "./setup.js";

const $ = (id) => document.getElementById(id);
const DAY = 24 * 60 * 60 * 1000;

// What every page shares: the settings, messages and moving between pages.
const app = {
  settings: null,
  engine: null,
  page: null,
  given: null, // a game from outside, for the start page to open

  async refresh() {
    try {
      this.take(await get("/api/state"));
    } catch (error) {
      this.fail(error);
    }
  },

  take(state) {
    this.settings = state.settings;
    this.engine = state.engine;
    this.practice = state.practice;
    this.version = state.version;
    this.folder = state.folder;
    document.documentElement.dataset.theme = state.settings.theme;
    document.documentElement.dataset.board = state.settings.board;
    $("due").textContent = state.practice.due;
    $("due").hidden = !state.practice.due;
    drawSetup(state.jobs.find((job) => job.kind === "install"));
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
    message($("notice"), error.message);
  },

  // Starts a review and opens it straight away.
  async review(pgn, side) {
    const started = await post("/api/review", { pgn, side });
    this.running = started;
    location.hash = `#/review/${started.job.id}`;
  },

  // Takes a game to the start page, wherever the user is now.
  open(text) {
    this.given = text;
    if (/^#?\/?(new)?$/.test(location.hash)) show();
    else location.hash = "#/new";
  },
};

// The two bars above the page: one for problems and one for news.
function message(box, text, ...actions) {
  box.replaceChildren(el("p", {}, text), el("div", { class: "inline" }, actions, button("Dismiss", () => (box.hidden = true), { class: "quiet" })));
  box.hidden = false;
}

// Offers the one-time Stockfish download until an engine is available. The
// download goes on when the page is reloaded, so it may already be running.
let installing = false;

function drawSetup(job) {
  const box = $("setup");
  if (app.engine.ready) {
    box.hidden = true;
    return;
  }
  if (installing) return;
  const bar = el("progress", { max: 100, value: 0, hidden: true, "aria-label": "Download progress" });
  const watch = async (running) => {
    installing = true;
    start.disabled = true;
    bar.hidden = false;
    try {
      const { id } = running ?? (await post("/api/engine/install"));
      const done = await follow(id, (update) => {
        bar.max = update.total || 100;
        bar.value = update.done;
      });
      if (done.status !== "done") throw new Error(done.error ?? "The download was stopped.");
    } catch (error) {
      app.fail(error);
    }
    installing = false;
    await app.refresh();
  };
  const start = button("Download Stockfish", () => watch(), { class: "primary" });
  box.replaceChildren(el("div", {}, el("h2", {}, "One thing to set up"),
    el("p", {}, "Explain My Move uses Stockfish, a free chess engine, to judge moves. It needs to be downloaded once (about 80 MB)."), bar), start);
  box.hidden = false;
  if (job) watch(job);
}

// Pages. Each returns { node, leave?, keydown?, redraw? }.
const pages = {
  new: () => newPage(app),
  games: () => gamesPage(app),
  insights: () => insightsPage(app),
  setup: (fen) => setupPage(app, fen ? decodeURIComponent(fen) : ""),
  async practice(id) {
    const page = new PracticePage(app, Number(id) || null);
    await page.next();
    return page;
  },
  async game(id, ply) {
    const page = new ReviewPage(app);
    await page.openSaved(Number(id), Number(ply) || 0);
    return page;
  },
  // A review that is still running. After a reload the server is asked for it.
  async review(id) {
    let started = app.running;
    app.running = null;
    if (started?.job.id !== Number(id)) {
      started = await get(`/api/review/${Number(id)}`).catch(() => null);
      if (!started) return pages.games();
      if (started.job.status === "done") return pages.game(started.job.result.game_id);
    }
    const page = new ReviewPage(app);
    page.openRunning(started).catch((error) => app.fail(error));
    return page;
  },
  async position(fen) {
    const page = new ReviewPage(app);
    page.openPosition(fen ? decodeURIComponent(fen) : "");
    return page;
  },
};
const SECTION = { game: "games", review: "games", position: "new", setup: "new" };

let visit = 0;

async function show() {
  if (!app.settings) return; // still starting. The last lines of this file come back here.
  const mine = ++visit;
  const [name, ...rest] = location.hash.replace(/^#\/?/, "").split("/");
  const open = pages[name] ?? pages.new;
  $("notice").hidden = true;
  app.page?.leave?.();
  let page;
  try {
    page = await open(...rest);
  } catch (error) {
    if (mine === visit) app.fail(error);
    page = { node: el("p", { class: "empty" }, "This page could not be opened.") };
  }
  if (mine !== visit) return page.leave?.();
  app.page = page;
  $("main").replaceChildren(page.node);
  const section = SECTION[name] ?? (pages[name] ? name : "new");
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

// Keys

document.addEventListener("keydown", (event) => {
  if (event.ctrlKey || event.metaKey || event.altKey || document.querySelector("dialog[open]")) return;
  if (event.target.closest?.("input, textarea, select, .picker")) return;
  if (event.key === "?") return openDialog("help", helpPanel);
  app.page?.keydown?.(event);
});

// Settings and help

function openDialog(id, build) {
  const dialog = $(id);
  dialog.replaceChildren(build(() => dialog.close()));
  dialog.showModal();
  // Start at the title, not at the first thing that can be changed.
  dialog.querySelector("h2").focus();
  dialog.scrollTop = 0;
}

for (const dialog of document.querySelectorAll("dialog")) {
  // A click on the dark area around it closes it.
  dialog.addEventListener("pointerdown", (event) => {
    if (event.target !== dialog) return;
    const box = dialog.getBoundingClientRect();
    const inside = event.clientX > box.left && event.clientX < box.right && event.clientY > box.top && event.clientY < box.bottom;
    if (!inside) dialog.close();
  });
}
$("open-help").addEventListener("click", () => openDialog("help", helpPanel));
$("open-settings").addEventListener("click", () => openDialog("settings", (close) => settingsPanel(app, close)));

// Games from outside: dropped on the window, pasted anywhere, or opened with the app

let inside = 0; // drag events come from every element the file passes over
const hasFile = (event) => event.dataTransfer?.types.includes("Files");
const dragging = (on) => {
  inside = on ? inside : 0;
  $("drop").hidden = !on;
};
window.addEventListener("dragenter", (event) => {
  if (!hasFile(event)) return;
  event.preventDefault();
  inside += 1;
  dragging(true);
});
window.addEventListener("dragleave", (event) => {
  if (hasFile(event) && --inside <= 0) dragging(false);
});
window.addEventListener("dragover", (event) => {
  if (hasFile(event)) event.preventDefault(); // otherwise the file would replace the app
});
window.addEventListener("drop", async (event) => {
  if (!hasFile(event)) return;
  event.preventDefault();
  dragging(false);
  try {
    app.open(await fileText(event.dataTransfer.files[0]));
  } catch (error) {
    app.fail(error);
  }
});

document.addEventListener("paste", (event) => {
  if (event.target.closest?.("input, textarea") || document.querySelector("dialog[open]")) return;
  const text = event.clipboardData.getData("text").trim();
  if (isFen(text) || /^(\[\w+ "|1\.)|(lichess\.org|chess\.com)\//.test(text)) app.open(text);
});

async function openInbox() {
  const { pgn } = await post("/api/inbox");
  if (pgn) app.open(pgn);
}

// The connection to the server. It also tells the server that a page is open,
// so the app can stop when the last one is closed.
const line = new EventSource("/api/alive");
line.addEventListener("inbox", () => openInbox().catch((error) => app.fail(error)));

let finished = 0;
line.addEventListener("reviewed", (event) => {
  const { job, game, title } = JSON.parse(event.data);
  if (app.page instanceof ReviewPage && app.page.job === job) return; // already watching it
  if (location.hash === "#/games") return; // the list shows it
  finished = $("news").hidden ? 1 : finished + 1;
  message($("news"), finished === 1 ? `Your review of ${title} is ready` : `${plural(finished, "review")} are ready`,
    el("a", { class: "button", href: finished === 1 ? `#/game/${game}` : "#/games", onclick: () => ($("news").hidden = true) }, "Open"));
  app.refresh();
});

// The app's own window has a plain right-click menu made for web pages. Only
// the parts for text make sense here.
if (window.chrome?.webview) {
  document.addEventListener("contextmenu", (event) => {
    if (!event.target.closest("input, textarea") && getSelection().isCollapsed) event.preventDefault();
  });
}

async function lookForUpdate() {
  if (app.settings.updates !== "on" || Date.now() - Number(localStorage.getItem("checked")) < DAY) return;
  const { checked, version, page } = await get("/api/update");
  if (checked) localStorage.setItem("checked", String(Date.now()));
  if (version) {
    message($("news"), `Version ${version} of Explain My Move is out. You have ${app.version}.`,
      el("a", { class: "button", href: page, target: "_blank", rel: "noopener" }, "Get it"));
  }
}

try {
  const state = await get("/api/state");
  app.take(state);
  const { pgn } = await post("/api/inbox");
  app.given = pgn;
  if (pgn && location.hash && location.hash !== "#/new") location.hash = "#/new";
  else await show();
  if (state.set_aside) {
    message($("notice"), `Your saved games could not be read, so a new list was started. The old file was kept: ${state.set_aside}`);
  }
  lookForUpdate().catch(() => {}); // it can wait until tomorrow
} catch (error) {
  app.fail(error);
}
