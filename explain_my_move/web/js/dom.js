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

const DAY = new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short", year: "numeric" });

export function day(iso) {
  const date = new Date(`${iso}T12:00:00`);
  return Number.isNaN(date.getTime()) ? "Date unknown" : DAY.format(date);
}
