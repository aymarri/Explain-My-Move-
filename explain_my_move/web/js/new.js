import { get, post } from "./api.js";
import { isFen } from "./board.js";
import { accuracy, button, day, el, fileText, plural, result } from "./dom.js";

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
    id: "pgn", rows: 7, spellcheck: "false",
    placeholder: "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6",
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
    if (isFen(pgn)) return void (location.hash = `#/position/${encodeURIComponent(pgn.trim())}`);
    const { games, more } = await post("/api/read", { pgn });
    if (games.length === 1) await app.review(games[0].pgn);
    else showGames(games, more);
  };
  const go = el("button", { type: "submit", class: "primary" }, "Review this game");
  const file = el("input", {
    type: "file", accept: ".pgn,.txt", class: "hidden-input", id: "file",
    onchange: async () => {
      const [chosen] = file.files;
      if (!chosen) return;
      await busy(go, async () => {
        const pgn = await fileText(chosen);
        file.value = "";
        await openText(pgn);
      })();
    },
  });
  const paste = el(
    "form",
    { class: "card paste", onsubmit: busy(go, () => openText(text.value)) },
    el("h1", {}, "Find out why your moves worked, or didn't"),
    el("p", {}, "Paste a game (PGN) or a link to a Lichess game. Every move gets a grade and a reason you can see on the board."),
    el("label", { for: "pgn", class: "hidden-label" }, "Game in PGN format, or a link"),
    text,
    el("div", { class: "actions" }, go, el("label", { for: "file", class: "button" }, "Open a file"), file,
      button("Try an example", (event) => busy(event.currentTarget, () => app.review(EXAMPLE))(), { class: "quiet" })),
  );

  // Fetching from Lichess and Chess.com
  const site = el("select", { id: "site" }, el("option", { value: "lichess" }, "Lichess"), el("option", { value: "chess.com" }, "Chess.com"));
  site.value = localStorage.getItem("site") ?? "lichess";
  const player = el("input", { id: "player", type: "text", autocomplete: "off", spellcheck: "false", required: true, value: app.settings.names[0] ?? "" });
  const me = el("input", { id: "me", type: "checkbox", checked: true });
  const find = el("button", { type: "submit" }, "Find games");
  const fetchForm = el(
    "form",
    {
      class: "card",
      onsubmit: busy(find, async () => {
        const name = player.value.trim();
        const { games } = await post("/api/import", { site: site.value, player: name, limit: 30 });
        localStorage.setItem("site", site.value);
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
  const position = el(
    "section",
    { class: "card" },
    el("h2", {}, "Ask about a position"),
    el("p", {}, "Put the pieces where you want them and play moves to see what is good or bad about them."),
    el("div", { class: "actions" }, el("a", { class: "button", href: "#/setup" }, "Set up a position"),
      el("a", { class: "button quiet", href: "#/position" }, "Starting position")),
  );

  // The last few reviews, to go on where you left off.
  const recent = el("section", { class: "recent" });
  const { games: saved } = await get("/api/games");
  if (saved.length) {
    const latest = [...saved].sort((a, b) => b.added.localeCompare(a.added) || b.id - a.id).slice(0, 3);
    recent.append(
      el("div", { class: "found-head" }, el("h2", {}, "Last reviewed"), saved.length > 3 && el("a", { href: "#/games" }, `All ${saved.length} games`)),
      el("ul", { class: "game-list" }, latest.map((game) => el("li", {}, el("a", { href: `#/game/${game.id}` },
        el("span", { class: "players" }, el("b", {}, game.white), " against ", el("b", {}, game.black)),
        el("span", { class: "result" }, result(game.result)),
        el("span", { class: "detail" }, [day(game.played), game.opening].filter(Boolean).join(" · ")),
        el("span", { class: "score" }, `${accuracy(game.white_accuracy)} / ${accuracy(game.black_accuracy)}`, el("small", {}, "accuracy")))))));
  }

  function showGames(games, more = false) {
    if (!games.length) return void results.replaceChildren(el("p", { class: "standing" }, "No games were found for this player."));
    const boxes = games.map((game) => el("input", { type: "checkbox", "aria-label": `${game.white} against ${game.black}` }));
    const fresh = games.filter((game) => !game.saved).length;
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
        fresh > 0 && button(fresh === games.length ? "Tick all" : `Tick the ${fresh} new`, () => { boxes.forEach((b, i) => (b.checked = !games[i].saved)); count(); }, { class: "quiet" }), start),
      el("ul", { class: "game-list" }, games.map((game, i) =>
        el("li", {}, el("label", {}, boxes[i],
          el("span", { class: "players" }, el("b", {}, game.white), " against ", el("b", {}, game.black)),
          el("span", { class: "result" }, result(game.result)),
          el("span", { class: "detail" }, [day(game.date.replaceAll(".", "-").replace(/-\?\?.*$/, "")), game.opening, plural(game.moves, "move")].filter(Boolean).join(" · "),
            game.saved && [" · ", el("a", { href: `#/game/${game.saved}` }, "Already reviewed")]))))),
    );
    for (const box of boxes) box.addEventListener("change", count);
    count();
    results.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  // A game that came from outside: opened with the app, dropped or pasted.
  const given = app.given;
  app.given = null;
  if (given) {
    text.value = given.length < 20000 ? given : "";
    busy(go, () => openText(given))();
  }
  return { node: el("div", { class: "new" }, paste, el("div", { class: "ways" }, fetchForm, position), results, recent) };
}
