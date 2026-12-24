import { post } from "./api.js";
import { button, day, el, plural } from "./dom.js";

// Paul Morphy's most famous game, played at the Paris opera in 1858.
const EXAMPLE = `[Event "Paris"]
[Date "1858.11.02"]
[White "Paul Morphy"]
[Black "Duke Karl and Count Isouard"]
[Result "1-0"]

1. e4 e5 2. Nf3 d6 3. d4 Bg4 4. dxe5 Bxf3 5. Qxf3 dxe5 6. Bc4 Nf6 7. Qb3 Qe7
8. Nc3 c6 9. Bg5 b5 10. Nxb5 cxb5 11. Bxb5+ Nbd7 12. O-O-O Rd8 13. Rxd7 Rxd7
14. Rd1 Qe6 15. Bxd7+ Nxd7 16. Qb8+ Nxb8 17. Rd8# 1-0`;

export async function newPage(app) {
  const results = el("section", { class: "found", "aria-live": "polite" });
  const text = el("textarea", {
    id: "pgn", rows: 9, spellcheck: "false",
    placeholder: "1. e4 e5 2. Nf3 Nc6 3. Bb5 ...",
  });

  // Runs a task with the button switched off, and reports what goes wrong.
  const busy = (node, task) => async (event) => {
    event?.preventDefault();
    node.disabled = true;
    try {
      await task();
    } catch (error) {
      app.fail(error);
    } finally {
      node.disabled = false;
    }
  };

  const openText = async (pgn) => {
    const { games, more } = await post("/api/read", { pgn });
    if (games.length === 1) await app.review(games[0].pgn);
    else showGames(games, more);
  };
  const go = el("button", { type: "submit", class: "primary" }, "Review this game");
  const file = el("input", {
    type: "file", accept: ".pgn,.txt", class: "hidden-input", id: "file",
    onchange: async () => {
      if (!file.files[0]) return;
      text.value = await file.files[0].text();
      file.value = "";
      await busy(go, () => openText(text.value))();
    },
  });
  const paste = el(
    "form",
    { class: "card paste", onsubmit: busy(go, () => openText(text.value)) },
    el("h1", {}, "Find out why your moves worked, or didn't"),
    el("p", {}, "Paste a game in PGN format. Every move gets a grade and a reason you can see on the board."),
    el("label", { for: "pgn", class: "hidden-label" }, "Game in PGN format"),
    text,
    el("div", { class: "actions" }, go, el("label", { for: "file", class: "button" }, "Open a file"), file,
      button("Try an example", (event) => busy(event.currentTarget, () => app.review(EXAMPLE))(), { class: "quiet" })),
  );
  paste.addEventListener("dragover", (event) => event.preventDefault());
  paste.addEventListener("drop", async (event) => {
    const dropped = event.dataTransfer.files[0];
    if (!dropped) return;
    event.preventDefault();
    text.value = await dropped.text();
  });

  // Fetching from Lichess and Chess.com
  const site = el("select", { id: "site" }, el("option", { value: "lichess" }, "Lichess"), el("option", { value: "chess.com" }, "Chess.com"));
  const player = el("input", { id: "player", type: "text", autocomplete: "off", spellcheck: "false", required: true, value: app.settings.names[0] ?? "" });
  const me = el("input", { id: "me", type: "checkbox", checked: true });
  const find = el("button", { type: "submit", class: "primary" }, "Find games");
  const fetchForm = el(
    "form",
    {
      class: "card",
      onsubmit: busy(find, async () => {
        const name = player.value.trim();
        const { games } = await post("/api/import", { site: site.value, player: name, limit: 20 });
        const known = app.settings.names.map((n) => n.toLowerCase());
        if (me.checked && !known.includes(name.toLowerCase())) await app.save({ names: [...app.settings.names, name] });
        showGames(games);
      }),
    },
    el("h2", {}, "Get your recent games"),
    el("div", { class: "field" }, el("label", { for: "site" }, "Site"), site),
    el("div", { class: "field" }, el("label", { for: "player" }, "Player name"), player),
    el("label", { class: "check" }, me, "This is me"),
    el("div", { class: "actions" }, find),
  );

  // Looking at a single position
  const fen = el("input", { id: "fen", type: "text", autocomplete: "off", spellcheck: "false", placeholder: "Starting position" });
  const position = el(
    "form",
    {
      class: "card",
      onsubmit: (event) => {
        event.preventDefault();
        location.hash = `#/position/${encodeURIComponent(fen.value.trim())}`;
      },
    },
    el("h2", {}, "Ask about a position"),
    el("p", {}, "Set up any position and play moves to see what is good or bad about them."),
    el("div", { class: "field" }, el("label", { for: "fen" }, "Position (FEN), or leave empty"), fen),
    el("div", { class: "actions" }, el("button", { type: "submit" }, "Open the board")),
  );

  function showGames(games, more = false) {
    const boxes = games.map((game) => el("input", { type: "checkbox", "aria-label": `${game.white} against ${game.black}` }));
    const start = button("", async () => {
      start.disabled = true;
      const picked = games.filter((_, i) => boxes[i].checked);
      try {
        if (picked.length === 1) return await app.review(picked[0].pgn);
        for (const game of picked) await post("/api/review", { pgn: game.pgn });
        location.hash = "#/games";
      } catch (error) {
        app.fail(error);
        start.disabled = false;
      }
    }, { class: "primary" });
    const count = () => {
      const n = boxes.filter((b) => b.checked).length;
      start.textContent = n ? `Review ${plural(n, "game")}` : "Tick the games to review";
      start.disabled = n === 0;
    };
    results.replaceChildren(
      el("div", { class: "found-head" }, el("h2", {}, more ? `The first ${games.length} games` : `${plural(games.length, "game")} found`),
        button("Tick all", () => { for (const b of boxes) b.checked = true; count(); }, { class: "quiet" }), start),
      el("ul", { class: "game-list" }, games.map((game, i) =>
        el("li", {}, el("label", {}, boxes[i],
          el("span", { class: "players" }, el("b", {}, game.white), " against ", el("b", {}, game.black)),
          el("span", { class: "result" }, game.result.replace("1/2-1/2", "½-½")),
          el("span", { class: "detail" }, [day(game.date.replaceAll(".", "-").replace(/^.*\?.*$/, "")), game.opening, plural(game.moves, "move")].filter(Boolean).join(" · ")))))),
    );
    for (const box of boxes) box.addEventListener("change", count);
    count();
    results.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  return { node: el("div", { class: "new" }, paste, el("div", { class: "ways" }, fetchForm, position), results) };
}
