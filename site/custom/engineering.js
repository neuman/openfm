// SPDX-License-Identifier: Apache-2.0
// custom/engineering.js — Engineering page entry point with upgraded studio PBR
// 3D viewer, realistic KiCad PCB rendering, and Gripster-style color picker.

import { el, mount, $, svg } from "../lib/dom.js";
import { lookOf } from "../lib/format.js";
import { renderMap, mapList } from "../lib/map.js";
import { createDrawer } from "../lib/drawer.js";
import { renderSections, renderNext, renderProse } from "../lib/sections.js";
import { readBuild, watchBuild } from "../lib/live.js";
import { verdictBlock } from "../lib/verdict.js";
import { themeButton, menuName } from "../lib/theme.js";
import { paintBuild } from "../lib/banner.js";
import { renderImage, renderDiagram } from "../lib/stage.js";
import { figureTag, figureLegends, figureStill, flatToggle } from "../lib/figures.js";
import { createViewer } from "./viewer3d.js";
import { createColorPanel } from "./color_picker.js";
import { COLOR_PARTS } from "./palette.js";

const PHONE = window.matchMedia ? window.matchMedia("(max-width: 759px)") : null;
const CALM = window.matchMedia ? window.matchMedia("(prefers-reduced-motion: reduce)") : null;

const ICONS = {
  spin: '<path fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" d="M12 5a7 7 0 1 1-6.3 4M5 4v5h5"/>',
  colors: '<circle cx="9.2" cy="9.2" r="5.2" fill="currentColor" opacity=".92"/><circle cx="15" cy="14.8" r="5.2" fill="currentColor" opacity=".42"/>',
  wire: '<path fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" d="M12 3l8 5v8l-8 5-8-5V8l8-5zm0 0v18M4 8l16 8M20 8L4 16"/>',
  reset: '<path fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" d="M4 12a8 8 0 1 0 2.3-5.7M4 4v4h4"/>',
};

function ctlIcon(name) {
  const s = svg("svg", { class: "ofm-icon", viewBox: "0 0 24 24", width: "16", height: "16", "aria-hidden": "true" });
  s.innerHTML = ICONS[name] || "";
  return s;
}

function ctlBtn(name, label, spec = {}) {
  return el("button", { class: "ofm-ctl", type: "button", title: label, ...spec },
    ctlIcon(name), el("span", { class: "ofm-ctl-label", text: label }));
}

const page = {
  doc: null,
  map: null,
  state: null,
  build: null,
  drawer: null,
  mapApi: null,
  worstFirst: false,
  repView: null,
  viewer: null,
  colorPopover: null,
};

themeButton();
boot();

async function boot() {
  let docs;
  try {
    docs = await Promise.all(["data/page.json", "data/map.json", "data/state.json"].map(fetchJson));
  } catch (err) {
    noData(err);
    return;
  }
  [page.doc, page.map, page.state] = docs;
  page.build = await readBuild();
  render();
  watchBuild(refresh, showBuild, page.build);
}

async function fetchJson(url) {
  const res = await fetch(url, { cache: "no-store" });
  if (!res.ok) throw new Error(`${url}: ${res.status} ${res.statusText}`);
  return res.json();
}

async function refresh(build) {
  let docs;
  try {
    docs = await Promise.all(["data/page.json", "data/map.json", "data/state.json"].map(fetchJson));
  } catch (_err) {
    return;
  }
  [page.doc, page.map, page.state] = docs;
  page.build = build;
  const scroll = window.scrollY;
  render({ again: true });
  window.scrollTo(0, scroll);
}

function closeColorPopover({ focus = false } = {}) {
  if (!page.colorPopover) return;
  const { panel, btn } = page.colorPopover;
  panel.hidden = true;
  btn.setAttribute("aria-expanded", "false");
  page.colorPopover = null;
  if (focus) btn.focus();
}

document.addEventListener("keydown", (ev) => {
  if (ev.key === "Escape" && page.colorPopover) closeColorPopover({ focus: true });
});
document.addEventListener("pointerdown", (ev) => {
  if (!page.colorPopover) return;
  const anchor = page.colorPopover.panel.parentElement;
  if (anchor && !anchor.contains(ev.target)) closeColorPopover();
});

function render({ again = false } = {}) {
  const doc = page.doc;
  const words = doc.words || {};
  const headings = words.headings || {};
  const meta = doc.meta || {};
  if (meta.name) document.title = $(".viewnav") ? `${meta.name} · Engineering` : meta.name;
  menuName(meta);

  if (!page.drawer) {
    page.drawer = createDrawer(doc, page.map, {
      onChange: (kind, key) => {
        if (!page.mapApi || !page.mapApi.select) return;
        if (kind) page.mapApi.select(kind, key); else page.mapApi.clear();
      },
    });
    document.body.appendChild(page.drawer.element);
  } else {
    page.drawer.update(doc, page.map);
  }
  const openClaim = (id) => page.drawer.open("claim", id);

  mount($("#name"), meta.name || "", meta.revision ? el("span", { class: "rev", text: meta.revision }) : null);

  const rep = doc.representation || {};
  if (!again || page.repView !== repKeyOf(rep)) representation(rep, words);

  mount($("#verdict"), ...verdictBlock(doc.verdict || {}, words));
  mount($("#description"), ...description(doc, openClaim));

  mount($("#map-title"), headings.map || "");
  mount($("#map-legend"), ...legend(page.map, words));
  mapCaption(page.map, words);
  drawMap();

  mount($("#boards"), ...renderSections(doc, { onClaim: openClaim, build: page.build }));
  mount($("#next-title"), headings.next || "");
  mount($("#next-body"), ...renderNext(doc, { onClaim: openClaim }));
  mount($("#technical-link"), headings.technical || "technical.html");
  showBuild(page.build);
  if (!again) applyHash();
}

function description(doc, openClaim) {
  const prose = renderProse(doc.intro, doc, { onClaim: openClaim });
  if (prose) return [prose];
  const desc = doc.description || {};
  return [
    desc.summary ? el("p", { class: "lede", text: desc.summary }) : null,
    desc.notice ? el("p", { class: "nk-notice", text: desc.notice }) : null,
  ];
}

const repKeyOf = (rep) => `${rep.view}|${JSON.stringify(rep.figure || null)}`;

async function representation(rep, words) {
  const host = $("#representation");
  closeColorPopover();
  if (page.viewer) { page.viewer.dispose(); page.viewer = null; }
  page.repView = repKeyOf(rep);
  let view = rep.view ? ((page.state && page.state.views) || []).find((v) => v.id === rep.view) : null;
  const fig = rep.figure || null;
  if (view && fig && rep.kind === "field") view = { ...view, kind: "field", src: fig.field_src || view.src };
  const tag = fig ? figureTag(fig, words) : null;
  if (!view) {
    mount(host, el("div", { class: "rep-empty" }, el("p", { text: rep.notice || "" })));
    return;
  }
  if (view.data_url && !(view.data && Object.keys(view.data).length)) {
    try { view.data = await fetchJson(view.data_url); } catch (_err) { /* ok */ }
  }
  const caption = rep.title ? el("p", { class: "rep-caption small", text: rep.title }) : null;
  const explodes = !fig || (rep.controls || []).includes("explode");
  if (rep.kind === "model3d" || rep.kind === "field") {
    const frame = el("div", { class: "viewer-host" });
    const slider = el("input", {
      class: "explode-slider", type: "range", min: "0", max: "100",
      value: "0", "aria-label": "Explode the assembly",
      oninput: (ev) => page.viewer && page.viewer.setExplode(Number(ev.target.value) / 100),
    });
    const explodeLabel = el("label", { class: "explode" },
      el("span", { class: "explode-cap explode-cap--l", text: "Assembled" }), slider,
      el("span", { class: "explode-cap explode-cap--r", text: "Exploded" }));
    const btnGroup = el("div", { class: "ofm-ctl-group" });
    const pill = el("div", { class: "control-bar", role: "toolbar", "aria-label": "Viewer controls" },
      explodeLabel, btnGroup);
    pill.hidden = true;

    const box = el("div", { class: "viewer ofm-viewer", id: "hero3d" }, frame,
      el("div", { class: "hint", text: "Drag to turn · Scroll to zoom · Colors & Explode below" }), pill);
    mount(host, box, caption, tag, fig ? figureLegends(fig) : null);

    let spinBtn = null;
    const pressed = { spin: false };

    page.viewer = createViewer({
      host: frame,
      view,
      field: !!fig,
      light: fig ? (fig.light || "") : undefined,
      onSpinStop: () => {
        pressed.spin = false;
        if (spinBtn) spinBtn.setAttribute("aria-pressed", "false");
      },
      onReady: (api) => {
        const showExplode = explodes && api.canExplode;
        explodeLabel.hidden = !showExplode;

        const tools = [];
        spinBtn = ctlBtn("spin", "Spin", { "aria-pressed": String(pressed.spin) });
        spinBtn.addEventListener("click", () => {
          pressed.spin = spinBtn.getAttribute("aria-pressed") !== "true";
          spinBtn.setAttribute("aria-pressed", String(pressed.spin));
          api.setSpin(pressed.spin);
        });
        tools.push(spinBtn);

        let colorCtrl = null;
        if (!fig && api.hasNamedMaterials(COLOR_PARTS.map((p) => p.material))) {
          const colorBtn = ctlBtn("colors", "Colors", { "aria-expanded": "false", "aria-haspopup": "dialog" });
          colorCtrl = createColorPanel(api, { onClose: () => closeColorPopover({ focus: true }) });
          colorBtn.addEventListener("click", () => {
            const same = page.colorPopover && page.colorPopover.panel === colorCtrl.panel;
            closeColorPopover();
            if (same) return;
            colorCtrl.panel.hidden = false;
            colorBtn.setAttribute("aria-expanded", "true");
            page.colorPopover = { panel: colorCtrl.panel, btn: colorBtn };
            colorCtrl.panel.focus({ preventScroll: true });
          });
          tools.push(el("div", { class: "ofm-pop-anchor" }, colorBtn, colorCtrl.panel));
        }

        const wireBtn = ctlBtn("wire", "Wireframe", { "aria-pressed": "false" });
        wireBtn.addEventListener("click", () => {
          const on = wireBtn.getAttribute("aria-pressed") !== "true";
          wireBtn.setAttribute("aria-pressed", String(on));
          api.setWireframe(on);
        });
        tools.push(wireBtn);

        const resetBtn = ctlBtn("reset", "Reset");
        resetBtn.addEventListener("click", () => {
          api.reset();
          api.home();
          slider.value = "0";
          wireBtn.setAttribute("aria-pressed", "false");
          if (colorCtrl) colorCtrl.apply();
          closeColorPopover();
        });
        tools.push(resetBtn);

        mount(btnGroup, ...tools);
        pill.hidden = false;

        const flat = flatToggle(api, fig && (fig.turn || {}).flat_word);
        if (flat) box.after(flat);
      },
      onError: (err) => {
        page.viewer = null;
        mount(frame, el("div", { class: "rep-empty" },
          el("p", { text: "The 3D view did not load." }),
          el("p", { class: "small", text: err && err.message ? err.message : String(err) })));
      },
    });
    return;
  }
  if (rep.kind === "image") {
    mount(host, el("div", { class: fig ? "rep-flat rep-figure" : "rep-flat" },
      fig ? figureStill(fig, view.src) : renderImage(view, [], null)), caption, tag,
      fig ? figureLegends(fig) : null,
      fig && fig.caption ? el("p", { class: "fig-caption", text: fig.caption }) : null);
    return;
  }
  const flat = el("div", { class: "rep-flat" });
  const note = el("div", {});
  mount(host, flat, note, caption);
  renderDiagram(view, flat, note);
}

function legend(map, words) {
  const tokens = (words.tokens || {});
  const on = new Set();
  const chips = (map.legend || []).map((item) => {
    const look = lookOf(item.token);
    const said = tokens[item.token] || {};
    const button = el("button", {
      class: "lgf", type: "button", "aria-pressed": "false",
      title: said.hint || "",
      onclick: () => {
        if (on.has(item.token)) on.delete(item.token); else on.add(item.token);
        button.setAttribute("aria-pressed", String(on.has(item.token)));
        if (page.mapApi && page.mapApi.showTokens) page.mapApi.showTokens(on.size ? on : null);
      },
    },
      lineSample(look),
      el("span", { class: `nk-glyph tone-${look.tone}`, "aria-hidden": "true", text: look.glyph }),
      el("span", { text: said.word || item.token }),
      el("span", { class: "lg-n", text: String(item.n) }));
    return button;
  });
  return [...chips, amberChip(map, words)].filter(Boolean);
}

function mapCaption(map, words) {
  const trace = (map && map.trace) || {};
  const said = (words && words.trace) || {};
  const desk = $(".maptools .cap-desk");
  if (desk && said.caption) {
    mount(desk, `${said.caption} Point at a line, a station or a group to show its links. Click one to see its evidence.`);
  }
  let note = $(".maptools .trace-note");
  if (!note && desk) {
    note = el("p", { class: "cap trace-note" });
    desk.after(note);
  }
  if (!note) return;
  const running = page.build && page.build.tracing && said.running ? said.running : "";
  mount(note, [trace.notice, trace.text, running].filter(Boolean).join(" "));
}

function amberChip(map, words) {
  const marked = (map.lines || []).filter((l) => (l.marks || []).includes("amber")).length;
  const said = ((words.trace || {}).amber_legend) || "";
  if (!marked || !said) return null;
  const button = el("button", {
    class: "lgf lg-amber", type: "button", "aria-pressed": "false",
    onclick: () => {
      const on = button.getAttribute("aria-pressed") !== "true";
      button.setAttribute("aria-pressed", String(on));
      if (page.mapApi && page.mapApi.showTokens) page.mapApi.showTokens(null, on ? "amber" : "");
    },
  },
    el("span", { class: "lg-amber-band", "aria-hidden": "true" }),
    el("span", { text: said }),
    el("span", { class: "lg-n", text: String(marked) }));
  return button;
}

function lineSample(look) {
  const ns = "http://www.w3.org/2000/svg";
  const s = document.createElementNS(ns, "svg");
  s.setAttribute("width", "26"); s.setAttribute("height", "10"); s.setAttribute("aria-hidden", "true");
  s.setAttribute("class", "lg-line");
  const p = document.createElementNS(ns, "path");
  p.setAttribute("d", "M2,5 H24");
  p.setAttribute("class", `track tk-${look.stroke || "dotted"} tone-${look.tone}`);
  s.appendChild(p);
  return s;
}

function drawMap() {
  const host = $("#map-host");
  const keep = page.mapApi && page.mapApi.view;
  if (page.mapApi && page.mapApi.destroy) page.mapApi.destroy();
  page.mapApi = null;
  const onSelect = (kind, key) => page.drawer.open(kind, key);
  const onBoard = (key) => {
    const target = document.getElementById(`board-${key}`);
    if (target) target.scrollIntoView({ behavior: "smooth", block: "start" });
  };
  const phone = PHONE && PHONE.matches;
  document.body.classList.toggle("map-phone", !!phone);
  if (phone) {
    mount(host, mapList(page.map, page.doc, { onSelect, onBoard }));
    return;
  }
  page.mapApi = renderMap(host, page.map, page.doc, {
    onSelect, onBoard, worstFirst: page.worstFirst,
    onRescale: () => drawMap(),
  });
  if (keep) page.mapApi.view = keep;
  const current = page.drawer && page.drawer.current;
  if (current) page.mapApi.select(current[0], current[1]);
}

if (PHONE && PHONE.addEventListener) PHONE.addEventListener("change", () => { if (page.map) drawMap(); });

$("#map-worst") && $("#map-worst").addEventListener("click", (ev) => {
  page.worstFirst = !page.worstFirst;
  ev.currentTarget.setAttribute("aria-pressed", String(page.worstFirst));
  if (page.map) drawMap();
});
$("#map-in") && $("#map-in").addEventListener("click", () => page.mapApi && page.mapApi.zoomIn());
$("#map-out") && $("#map-out").addEventListener("click", () => page.mapApi && page.mapApi.zoomOut());
$("#map-fit") && $("#map-fit").addEventListener("click", () => page.mapApi && page.mapApi.reset());

function showBuild(build) {
  const words = (page.doc && page.doc.words) || {};
  paintBuild(build, words);
  if (page.map && page.doc) mapCaption(page.map, words);
}

function applyHash() {
  const raw = decodeURIComponent((location.hash || "").replace(/^#/, ""));
  if (!raw) return;
  const m = raw.match(/^(claim|requirement|zone|station|board)=(.+)$/);
  if (m) { page.drawer.open(m[1], m[2]); return; }
  const target = document.getElementById(raw);
  if (target) target.scrollIntoView({ block: "start" });
}

function noData(err) {
  const isFile = location.protocol === "file:";
  mount($("#verdict"),
    el("p", { class: "verdict" }, el("b", { text: "This page has no data yet." })),
    el("p", { class: "small mono", text: err && err.message ? err.message : String(err) }),
    isFile
      ? el("p", {}, "Serve the page through a web server. Run ", el("code", { class: "mono", text: "nopekit site serve" }), ".")
      : el("p", {}, "Build the data from the project root with ", el("code", { class: "mono", text: "nopekit site build" }), "."));
}
