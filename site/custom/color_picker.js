// SPDX-License-Identifier: Apache-2.0
// custom/color_picker.js — Shared Gripster-style color picker popover for both
// the Marketing and Engineering 3D viewers.

import { el } from "../lib/dom.js";
import {
  COLOR_PARTS,
  buildMaterialColorMap,
  defaultColorSelections,
  swatchById,
  swatchesFor,
} from "./palette.js";

const STORAGE_KEY = "openfm1-colors:v1";

export function loadSavedColors() {
  const defaults = defaultColorSelections();
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return defaults;
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object") return defaults;
    return { ...defaults, ...parsed };
  } catch (_err) {
    return defaults;
  }
}

export function saveColors(selections) {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(selections));
  } catch (_err) {
    // private browsing mode
  }
}

export function clearSavedColors() {
  try {
    window.localStorage.removeItem(STORAGE_KEY);
  } catch (_err) {
    // private browsing mode
  }
}

/** Build the Gripster-style Colors popover panel and bind it to `viewer`.
 *  Returns `{ panel, apply, reset }` so callers can sync with viewer Reset. */
export function createColorPanel(viewer, { onClose } = {}) {
  let selections = loadSavedColors();
  const valueEls = new Map();
  const groupEls = new Map();

  function syncUiAndViewer() {
    viewer.setMaterialColors(buildMaterialColorMap(selections));
    for (const part of COLOR_PARTS) {
      const sw = swatchById(part, selections[part.id]);
      const valEl = valueEls.get(part.id);
      if (valEl && sw) valEl.textContent = sw.name;
      const grp = groupEls.get(part.id);
      if (grp) {
        grp.querySelectorAll(".ofm-swatch").forEach((btn) => {
          btn.setAttribute("aria-checked", String(btn.dataset.swatch === sw.id));
        });
      }
    }
  }

  const rows = COLOR_PARTS.map((part) => {
    const cur = swatchById(part, selections[part.id]);
    const valEl = el("span", { class: "ofm-color-value", text: cur.name });
    valueEls.set(part.id, valEl);

    const chips = swatchesFor(part).map((sw) => {
      const btn = el("button", {
        type: "button",
        role: "radio",
        class: `ofm-swatch${sw.translucent ? " ofm-swatch--clear" : ""}`,
        title: sw.name,
        "aria-label": `${part.label}: ${sw.name}`,
        "aria-checked": String(sw.id === cur.id),
        dataset: { swatch: sw.id },
        onclick: () => {
          selections[part.id] = sw.id;
          saveColors(selections);
          syncUiAndViewer();
        },
      });
      btn.style.setProperty("--sw", sw.hex);
      if (sw.translucent) {
        btn.style.setProperty("--sw-a", String(Math.max(0.55, sw.alpha ?? 0.6)));
      }
      return btn;
    });

    const grp = el("div", {
      class: "ofm-swatches",
      role: "radiogroup",
      "aria-label": part.label,
    }, ...chips);
    groupEls.set(part.id, grp);

    return el("div", { class: "ofm-color-row" },
      el("div", { class: "ofm-color-row-head" },
        el("span", { class: "ofm-color-label", text: part.label }),
        valEl),
      grp);
  });

  const resetBtn = el("button", {
    type: "button",
    class: "ofm-color-reset",
    text: "Reset colors",
    onclick: () => {
      selections = defaultColorSelections();
      clearSavedColors();
      syncUiAndViewer();
    },
  });

  const closeBtn = onClose
    ? el("button", {
        type: "button",
        class: "ofm-pop-close",
        "aria-label": "Close colors",
        text: "×",
        onclick: onClose,
      })
    : null;

  const panel = el("div", {
    class: "ofm-color-panel",
    role: "dialog",
    "aria-label": "Colors & finishes",
    tabindex: "-1",
    hidden: true,
  },
    el("div", { class: "ofm-color-head" },
      el("span", { class: "ofm-color-title", text: "Colors & Finishes" }),
      el("div", { class: "ofm-color-head-actions" }, resetBtn, closeBtn)),
    el("div", { class: "ofm-color-body" }, ...rows),
    el("p", {
      class: "ofm-color-note",
      text: "Presentation finishes only. Translucent shells reveal the routed 6-layer ENIG PCB inside.",
    }));

  // Apply saved colors immediately
  syncUiAndViewer();

  return {
    panel,
    apply() {
      selections = loadSavedColors();
      syncUiAndViewer();
    },
    reset() {
      selections = defaultColorSelections();
      clearSavedColors();
      syncUiAndViewer();
    },
  };
}
