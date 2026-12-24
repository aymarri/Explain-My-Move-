// Small helpers for building the page. Text always goes in as text, never as
// HTML, so player names and PGN comments cannot inject anything.

const SVG = "http://www.w3.org/2000/svg";

export function el(tag, props = {}, ...children) {
  return fill(document.createElement(tag), props, children);
}

export function svg(tag, props = {}, ...children) {
  return fill(document.createElementNS(SVG, tag), props, children);
}

function fill(node, props, children) {
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "value" || key === "checked") node[key] = value;
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

export function piece(code, className = "") {
  return svg("svg", { class: className, "aria-hidden": "true" }, svg("use", { href: `/web/pieces.svg#${code}` }));
}

// Line icons, drawn the way Lucide draws them.
const ICONS = {
  first: "M17 18l-6-6 6-6M7 6v12",
  back: "M15 18l-6-6 6-6",
  forward: "M9 18l6-6-6-6",
  last: "M7 18l6-6-6-6M17 6v12",
  play: "M8 5.5l10 6.5-10 6.5z",
  pause: "M9 6v12M15 6v12",
};

export function icon(name) {
  return svg("svg", { viewBox: "0 0 24 24", "aria-hidden": "true" }, svg("path", { d: ICONS[name] }));
}

// Accuracy is always written with one decimal.
export function accuracy(value) {
  return value === null || value === undefined ? "None" : value.toFixed(1);
}

export function button(label, onclick, props = {}) {
  return el("button", { type: "button", onclick, ...props }, label);
}

// A row of buttons where exactly one is active.
export function choice(label, options, current, onpick) {
  const group = el("div", { class: "choice", role: "group", "aria-label": label });
  for (const [value, text] of options) {
    group.append(
      button(
        text,
        () => {
          for (const b of group.children) b.setAttribute("aria-pressed", String(b.dataset.value === String(value)));
          onpick(value);
        },
        { "aria-pressed": String(value === current), "data-value": String(value) },
      ),
    );
  }
  return group;
}

export function plural(count, word, many = `${word}s`) {
  return `${count} ${count === 1 ? word : many}`;
}

export function moveName(move) {
  return `${move.number}${move.color === "white" ? "." : "..."}${move.san}`;
}

export function result(text) {
  return text.replace("1/2-1/2", "½-½");
}

const DAY = new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short", year: "numeric" });
const MONTH = new Intl.DateTimeFormat(undefined, { month: "short", year: "numeric" });

// A date like 2024-05-12. Old games often have only a year, or a year and month.
export function day(iso) {
  if (/^\d{4}$/.test(iso)) return iso;
  const whole = /^\d{4}-\d\d$/.test(iso);
  const date = new Date(`${whole ? `${iso}-15` : iso}T12:00:00`);
  if (Number.isNaN(date.getTime())) return "Date unknown";
  return (whole ? MONTH : DAY).format(date);
}

// Time on a chess clock: 9:05, 1:02:30, or 7.4 when it is nearly gone.
export function clock(seconds) {
  if (seconds < 10) return seconds.toFixed(1);
  const all = Math.floor(seconds);
  const [h, m, s] = [Math.floor(all / 3600), Math.floor(all / 60) % 60, all % 60];
  const two = (n) => String(n).padStart(2, "0");
  return h ? `${h}:${two(m)}:${two(s)}` : `${m}:${two(s)}`;
}

// A length of time in words: 8 seconds, 1 min 20 s.
export function duration(seconds) {
  if (seconds < 1) return "less than a second";
  const all = Math.round(seconds);
  if (all < 60) return plural(all, "second");
  if (all < 3600) return all % 60 ? `${Math.floor(all / 60)} min ${all % 60} s` : `${all / 60} min`;
  return `${Math.floor(all / 3600)} h ${Math.floor(all / 60) % 60} min`;
}

// The text of a file. Older chess programs save names like Müller in the
// Windows encoding instead of UTF-8.
export async function fileText(file) {
  if (file.size > 16 * 1024 * 1024) throw new Error("That file is too large. Files up to 16 MB can be opened.");
  const data = await file.arrayBuffer();
  try {
    return new TextDecoder("utf-8", { fatal: true }).decode(data);
  } catch {
    return new TextDecoder("windows-1252").decode(data);
  }
}

export async function copy(text, node) {
  const label = node.textContent;
  try {
    await navigator.clipboard.writeText(text);
    node.textContent = "Copied";
  } catch {
    node.textContent = "Could not copy";
  }
  setTimeout(() => (node.textContent = label), 1500);
}
