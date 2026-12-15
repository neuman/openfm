// SPDX-License-Identifier: Apache-2.0
// palette.js — Gripster-inspired curated material finishes for OpenFM-1.
//
// Translucent skeleton plastics (Atomic Purple, Smoke Clear, Crystal Clear,
// Glacier Ice) are shell-only so you can admire the populated 6-layer ENIG PCB
// right through the enclosure. Solid finishes work across shells, 95A TPU
// keymat, sharp keys, and PETG knobs, plus real JLCPCB PCB soldermask colors.

export const PLASTIC_PALETTE = [
  // Translucent skeleton plastics (shell only)
  { id: "atomic-purple", name: "Atomic Purple", hex: "#7a5aa6", alpha: 0.58, roughness: 0.32, translucent: true },
  { id: "smoke-clear",   name: "Smoke Clear",   hex: "#4b525e", alpha: 0.50, roughness: 0.30, translucent: true },
  { id: "crystal-clear", name: "Crystal Clear", hex: "#cfd6de", alpha: 0.38, roughness: 0.25, translucent: true },
  { id: "glacier-ice",   name: "Glacier Ice",   hex: "#6ba4d0", alpha: 0.54, roughness: 0.30, translucent: true },

  // Solid PETG & 95A TPU plastics
  { id: "frost-white",   name: "Frost White",   hex: "#e6e8ec", roughness: 0.42 },
  { id: "charcoal",      name: "Synth Charcoal",hex: "#282b32", roughness: 0.44 },
  { id: "grape",         name: "Grape",         hex: "#5e3f96", roughness: 0.42 },
  { id: "teal",          name: "Teal",          hex: "#1f8f90", roughness: 0.42 },
  { id: "berry",         name: "Berry",         hex: "#c43866", roughness: 0.42 },
  { id: "kiwi",          name: "Kiwi",          hex: "#86b834", roughness: 0.42 },
  { id: "dandelion",     name: "Dandelion",     hex: "#e4b82a", roughness: 0.42 },
  { id: "synth-orange",  name: "Synth Orange",  hex: "#de5a2c", roughness: 0.42 },
  { id: "trackpoint-red",name: "Crimson Red",   hex: "#c62828", roughness: 0.44 },
  { id: "midnight",      name: "Midnight Blue", hex: "#284682", roughness: 0.42 },
];

export const PCB_PALETTE = [
  { id: "pcb-green",  name: "JLCPCB Green", hex: "#0e5c2c", traceHex: "#1f8c4a", roughness: 0.30 },
  { id: "pcb-black",  name: "Matte Black",  hex: "#171a20", traceHex: "#2e3540", roughness: 0.42 },
  { id: "pcb-blue",   name: "Deep Blue",    hex: "#123c7a", traceHex: "#2766be", roughness: 0.30 },
  { id: "pcb-purple", name: "OSH Purple",   hex: "#3f1f6e", traceHex: "#6a3ba8", roughness: 0.30 },
  { id: "pcb-red",    name: "Crimson Red",  hex: "#7c161e", traceHex: "#b82a34", roughness: 0.30 },
  { id: "pcb-white",  name: "Arctic White", hex: "#e5e7e1", traceHex: "#c9cec4", roughness: 0.34 },
];

export const COLOR_PARTS = [
  {
    id: "shell",
    label: "Shell (PETG)",
    material: "shell_petg",
    defaultId: "atomic-purple",
    palette: PLASTIC_PALETTE,
    allowTranslucent: true,
  },
  {
    id: "keys",
    label: "Keys & Buttons (TPU)",
    material: "keys_tpu",
    defaultId: "frost-white",
    palette: PLASTIC_PALETTE,
    allowTranslucent: false,
    roughnessOverride: 0.68,
  },
  {
    id: "sharps",
    label: "Sharp Keys (TPU)",
    material: "sharps_tpu",
    defaultId: "charcoal",
    palette: PLASTIC_PALETTE,
    allowTranslucent: false,
    roughnessOverride: 0.68,
  },
  {
    id: "knobs",
    label: "Knobs (PETG)",
    material: "knobs_petg",
    defaultId: "charcoal",
    palette: PLASTIC_PALETTE,
    allowTranslucent: false,
    roughnessOverride: 0.38,
  },
  {
    id: "pcb",
    label: "PCB Soldermask",
    material: "pcb_soldermask",
    traceMaterial: "pcb_traces",
    defaultId: "pcb-green",
    palette: PCB_PALETTE,
    allowTranslucent: false,
  },
];

export function swatchesFor(part) {
  return part.allowTranslucent
    ? part.palette
    : part.palette.filter((sw) => !sw.translucent);
}

export function swatchById(part, id) {
  return part.palette.find((sw) => sw.id === id)
    || part.palette.find((sw) => sw.id === part.defaultId)
    || part.palette[0];
}

export function defaultColorSelections() {
  const out = {};
  for (const part of COLOR_PARTS) out[part.id] = part.defaultId;
  return out;
}

/** Expand part-level selections `{ shell: "atomic-purple", pcb: "pcb-black", ... }`
 *  into a glTF material-name -> swatch spec map for viewer3d.setMaterialColors(). */
export function buildMaterialColorMap(selections) {
  const map = new Map();
  for (const part of COLOR_PARTS) {
    const sw = swatchById(part, selections && selections[part.id]);
    if (!sw) continue;
    map.set(part.material, {
      hex: sw.hex,
      alpha: sw.alpha ?? 1,
      roughness: part.roughnessOverride !== undefined ? part.roughnessOverride : sw.roughness,
    });
    if (part.traceMaterial && sw.traceHex) {
      map.set(part.traceMaterial, {
        hex: sw.traceHex,
        alpha: 1,
        roughness: 0.28,
      });
    }
  }
  return map;
}
