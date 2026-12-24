import { button, choice, el } from "./dom.js";

export function settingsForm(app, close) {
  const { settings, engine } = app;
  const save = (changes) => app.save(changes).catch((error) => app.fail(error));
  const problem = el("p", { class: "error", role: "alert" });
  const names = el("input", { id: "names", type: "text", value: settings.names.join(", "), autocomplete: "off" });
  const path = el("input", { id: "engine-path", type: "text", value: settings.engine_path, placeholder: engine.path ?? "Not found", autocomplete: "off", spellcheck: "false" });

  return el(
    "form",
    {
      method: "dialog",
      onsubmit: async (event) => {
        event.preventDefault();
        try {
          await app.save({
            names: names.value.split(",").map((n) => n.trim()).filter(Boolean),
            engine_path: path.value.trim(),
          });
          close();
        } catch (error) {
          problem.textContent = error.message;
        }
      },
    },
    el("h2", {}, "Settings"),
    el("div", { class: "field" },
      el("label", { for: "names" }, "Your player names"),
      names,
      el("small", {}, "Separate them with commas. Games with these names count as yours in Practice and Insights.")),
    el("div", { class: "field" },
      el("span", {}, "How long to think"),
      choice("How long to think", [["quick", "Quick"], ["standard", "Standard"], ["deep", "Deep"]], settings.depth, (depth) => save({ depth })),
      el("small", {}, "Standard is right for most games. Deep takes about five times as long.")),
    el("div", { class: "field" },
      el("span", {}, "Wording"),
      choice("Wording", [["beginner", "Beginner"], ["intermediate", "Intermediate"]], settings.level, (level) => save({ level }))),
    el("div", { class: "field" },
      el("span", {}, "Colours"),
      choice("Colours", [["system", "Same as computer"], ["light", "Light"], ["dark", "Dark"]], settings.theme, (theme) => save({ theme }))),
    el("div", { class: "field" },
      el("label", { for: "engine-path" }, "Stockfish file"),
      path,
      el("small", {}, engine.ready ? `Using ${engine.path}` : "Leave this empty to use the built-in download.")),
    problem,
    el("div", { class: "actions" }, el("button", { type: "submit", class: "primary" }, "Save"), button("Cancel", close, { class: "quiet" })),
  );
}
