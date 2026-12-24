import { get, post } from "./api.js";
import { button, choice, el } from "./dom.js";

const ON_OFF = [["on", "On"], ["off", "Off"]];

// Every change counts at once, so there is nothing to save and nothing to undo.
export function settingsPanel(app, close) {
  const { settings, engine } = app;
  const problem = el("p", { class: "error", role: "alert" });
  const save = async (changes) => {
    try {
      await app.save(changes);
      problem.textContent = "";
      app.page?.redraw?.();
      return true;
    } catch (error) {
      problem.textContent = error.message;
      return false;
    }
  };
  const row = (label, control, help) =>
    el("div", { class: "setting" }, label, el("div", {}, control, help && el("small", {}, help)));
  const pick = (name, label, options, help) =>
    row(el("span", {}, label), choice(label, options, settings[name], (value) => save({ [name]: value })), help);

  const names = el("input", {
    id: "names", type: "text", value: settings.names.join(", "), autocomplete: "off", spellcheck: "false",
    onchange: () => save({ names: names.value.split(",").map((n) => n.trim()).filter(Boolean) }),
  });
  const using = el("small", {});
  const showEngine = () => (using.textContent = app.engine.ready ? `Using ${app.engine.path}` : "Leave this empty and the app finds it by itself.");
  const path = el("input", {
    id: "engine-path", type: "text", value: settings.engine_path, placeholder: "Chosen for you", autocomplete: "off", spellcheck: "false",
    onchange: async () => {
      if (await save({ engine_path: path.value.trim().replace(/^"|"$/g, "") })) showEngine();
    },
  });
  if (engine) showEngine();

  const news = el("small", { role: "status" });
  const check = button("Check now", async () => {
    check.disabled = true;
    news.textContent = "Checking";
    const { checked, version, page } = await get("/api/update").catch(() => ({}));
    news.replaceChildren(...(version
      ? [`Version ${version} is out. `, el("a", { href: page, target: "_blank", rel: "noopener" }, "Get it")]
      : [checked ? "You have the newest version." : "GitHub could not be reached. Check your connection."]));
    check.disabled = false;
  });

  return el("form", { onsubmit: (event) => { event.preventDefault(); document.activeElement?.blur(); } },
    el("h2", { tabindex: "-1" }, "Settings"),
    row(el("label", { for: "names" }, "Your player names"), names, "Separate them with commas. Games with these names count as yours in Practice and Insights."),
    pick("depth", "How long to think", [["quick", "Quick"], ["standard", "Standard"], ["deep", "Deep"]], "Standard is right for most games. Deep takes about five times as long."),
    pick("level", "Wording", [["beginner", "Beginner"], ["intermediate", "Intermediate"]]),
    pick("theme", "Colours", [["system", "Same as computer"], ["light", "Light"], ["dark", "Dark"]]),
    pick("board", "Board", [["green", "Green"], ["blue", "Blue"], ["brown", "Brown"], ["grey", "Grey"]]),
    pick("sound", "Move sounds", ON_OFF),
    pick("updates", "Look for new versions", ON_OFF, "Asks GitHub once a day which version is the newest. Nothing about you or your games is sent."),
    row(el("span", {}, "This version"), el("div", { class: "inline" }, el("span", {}, app.version), check), news),
    row(el("span", {}, "Saved games"), button("Open the folder", () => post("/api/folder").catch((error) => (problem.textContent = error.message))), app.folder),
    row(el("label", { for: "engine-path" }, "Stockfish file"), path, using),
    problem,
    el("p", { class: "standing about" }, "Explain My Move is free software under the GPL. Moves are judged by ",
      el("a", { href: "https://stockfishchess.org", target: "_blank", rel: "noopener" }, "Stockfish"), ". The code is on ",
      el("a", { href: "https://github.com/aymarri/Explain-My-Move-", target: "_blank", rel: "noopener" }, "GitHub"), "."),
    el("div", { class: "actions" }, button("Done", close, { class: "primary" })));
}
