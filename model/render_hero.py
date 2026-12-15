# SPDX-License-Identifier: Apache-2.0
"""Render a crisp publication-style hero figure (site/thumb.png) from OpenFM-1 3D CAD & KiCad SVG."""
from __future__ import annotations

import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, FancyBboxPatch, Rectangle
import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from openfm1_spec import (  # noqa: E402
    CONFIG,
    LIPO_CENTER_XY,
    SPEAKER_CENTER_XY,
    TFT_CENTER_XY,
    TOP_EDGE_IO,
    control_layout,
)


def render_hero(out_png: str, cfg=CONFIG) -> None:
    """Render front-panel human-factors drawing + internal cross-section stack-up."""
    controls = control_layout(cfg)
    fig, (ax1, ax2) = plt.subplots(
        2, 1, figsize=(9.6, 7.6), gridspec_kw={"height_ratios": [2.2, 1.0]}
    )
    fig.patch.set_facecolor("#f8fafc")

    # ---- Top Panel: Exact Top-Down Front Panel Layout (161.5 x 96.5 mm) ----
    ax1.set_facecolor("#f8fafc")
    hw, hh = cfg.outer_w_mm / 2.0, cfg.outer_h_mm / 2.0

    # PETG White/Light-Gray outer body
    body = FancyBboxPatch(
        (-hw, -hh), cfg.outer_w_mm, cfg.outer_h_mm,
        boxstyle=f"round,pad=0,rounding_size={cfg.corner_r_mm}",
        facecolor="#e8edf3", edgecolor="#334155", linewidth=2.0,
    )
    ax1.add_patch(body)

    # Dark TPU/Bezel recesses matching stock M-VAVE FM-1 aesthetic
    keybed_rec = FancyBboxPatch(
        (-74.0, -43.0), 148.0, 36.5,
        boxstyle="round,pad=0,rounding_size=5.0",
        facecolor="#27313d", edgecolor="#1e293b", linewidth=1.2,
    )
    ax1.add_patch(keybed_rec)
    btn_rec = FancyBboxPatch(
        (9.5, -1.5), 67.5, 22.5,
        boxstyle="round,pad=0,rounding_size=3.5",
        facecolor="#27313d", edgecolor="#1e293b", linewidth=1.2,
    )
    ax1.add_patch(btn_rec)
    oct_rec = FancyBboxPatch(
        (-68.5, -4.0), 26.5, 9.0,
        boxstyle="round,pad=0,rounding_size=2.0",
        facecolor="#27313d", edgecolor="#1e293b", linewidth=1.2,
    )
    ax1.add_patch(oct_rec)

    # 1.54" 240x240 IPS TFT screen
    tx, ty = TFT_CENTER_XY
    tft_bez = FancyBboxPatch(
        (tx - 17.5, ty - 17.5), 35.0, 35.0,
        boxstyle="round,pad=0,rounding_size=3.5",
        facecolor="#0f172a", edgecolor="#1e293b", linewidth=1.5,
    )
    ax1.add_patch(tft_bez)
    tft_act = Rectangle((tx - 14.0, ty - 14.0), 28.0, 28.0, facecolor="#132238", edgecolor="#38bdf8", linewidth=1.0)
    ax1.add_patch(tft_act)
    ax1.text(tx, ty + 6.5, "OpenFM-1", ha="center", va="center", color="#38bdf8", fontsize=8.5, fontweight="bold")
    ax1.text(tx, ty, "240×240 ST7789", ha="center", va="center", color="#cbd5e1", fontsize=6.5)
    ax1.text(tx, ty - 6.5, "AC7911BA · FM1 FW", ha="center", va="center", color="#4ade80", fontsize=6.0)

    # Controls (knobs, buttons, 27 keys)
    for c in controls.values():
        x, y = c["xy"]
        w, h = c["size"]
        if c["kind"] == "knob":
            kn = Circle((x, y), cfg.knob_dia_mm / 2.0, facecolor="#1e293b", edgecolor="#64748b", linewidth=1.5)
            ax1.add_patch(kn)
            if c["role"] == "pot":
                ax1.plot([x, x - 4.2], [y, y + 3.0], color="#f8fafc", linewidth=2.0)
            ax1.text(x, y + 8.5, c["label"], ha="center", va="bottom", fontsize=6.8, fontweight="bold", color="#334155")
        else:
            r = min(w, h) * 0.42 if "key" in c["kind"] else 1.5
            fc = "#3b4757" if c["kind"] != "black_key" else "#1f2937"
            kp = FancyBboxPatch(
                (x - w / 2.0, y - h / 2.0), w, h,
                boxstyle=f"round,pad=0,rounding_size={r}",
                facecolor=fc, edgecolor="#64748b", linewidth=0.9,
            )
            ax1.add_patch(kp)
            if "key" in c["kind"]:
                # Glowing vertical LED light-pipe slit
                slit = Rectangle((x - 0.55, y - h * 0.25), 1.1, h * 0.5, facecolor="#e0f2fe", edgecolor="none")
                ax1.add_patch(slit)
            else:
                tcol = "#4ade80" if c["label"] == "PLAY" else ("#f87171" if c["label"] == "REC" else "#f8fafc")
                ax1.text(x, y, c["label"], ha="center", va="center", fontsize=5.8, fontweight="bold", color=tcol)

    # Top-edge I/O callouts (staggered vertically so labels never collide)
    io_labels = {"usb_c": ("USB-C", 3.0), "pwr_switch": ("PWR SW", 7.8), "midi_in": ("MIDI IN", 3.0), "hp_out": ("HP OUT", 7.8)}
    for nm, (ix, iy) in TOP_EDGE_IO.items():
        lbl, dy = io_labels.get(nm, (nm.upper(), 4.0))
        ax1.plot([ix, ix], [iy, iy + dy], color="#0284c7", linewidth=1.2)
        ax1.text(ix, iy + dy + 0.6, lbl, ha="center", va="bottom",
                 fontsize=6.8, fontweight="bold", color="#0369a1")

    ax1.set_xlim(-hw - 8, hw + 8)
    ax1.set_ylim(-hh - 6, hh + 12)
    ax1.set_aspect("equal")
    ax1.set_title("OpenFM-1 — 161.5 × 96.5 × 28.5 mm PETG + 95A TPU Pocket FM Synth (Binary FM-1 Compatible)",
                  fontsize=11, fontweight="bold", color="#0f172a", pad=10)
    ax1.set_xlabel("X (mm)", fontsize=8.5)
    ax1.set_ylabel("Y (mm)", fontsize=8.5)
    ax1.grid(True, linestyle=":", alpha=0.35)

    # ---- Bottom Panel: Vertical Stack-Up Cross-Section (Z = 0 .. 28.5 mm) ----
    ax2.set_facecolor("#ffffff")
    layers = [
        (-70, 0.0, 140, 1.0, "#475569", "95A TPU Feet (0–1.0 mm)"),
        (-hw, 1.0, cfg.outer_w_mm, 2.0, "#cbd5e1", "PETG Bottom Shell Floor (1.0–3.0 mm)"),
        (LIPO_CENTER_XY[0] - 30, 3.0, 60.0, 6.2, "#eab308", "2000 mAh LiPo (3.0–9.2 mm; 1.3 mm swelling gap)"),
        (SPEAKER_CENTER_XY[0] - 14, 3.0, 28.0, 4.5, "#64748b", "28 mm Speaker"),
        (-cfg.pcb_w_mm / 2, 10.5, cfg.pcb_w_mm, 1.6, "#16a34a", "4-Layer JLCPCB Mainboard (10.5–12.1 mm)"),
        (tx - 17, 12.7, 34.0, 2.8, "#0f172a", "1.54\" ST7789 TFT"),
        (-73.5, 14.5, 147.0, 1.0, "#334155", "95A TPU Membrane (14.5–15.5 mm)"),
        (-hw, 15.5, cfg.outer_w_mm, 2.0, "#e2e8f0", "PETG Top Shell (15.5–17.5 mm)"),
        (-66, 17.5, 132.0, 2.0, "#475569", "95A TPU Keys (+2.0 mm)"),
        (10.0, 18.0, 12.0, 10.5, "#1e293b", "Knobs (28.5 mm)"),
    ]
    for x0, z0, lw, lh, col, lbl in layers:
        rect = Rectangle((x0, z0), lw, lh, facecolor=col, edgecolor="#0f172a", linewidth=0.8, alpha=0.88)
        ax2.add_patch(rect)
    ax2.annotate("28.5 mm total height (stock FM-1: 28.6 mm)", xy=(22, 28.5), xytext=(38, 25.0),
                 arrowprops=dict(arrowstyle="->", color="#0f172a"), fontsize=8, fontweight="bold")
    ax2.annotate("1.3 mm LiPo swelling clearance", xy=(48, 9.8), xytext=(55, 6.5),
                 arrowprops=dict(arrowstyle="->", color="#b45309"), fontsize=7.5, fontweight="bold", color="#b45309")
    ax2.annotate("JLCPCB EVQP2 SMD switches + 95A TPU membrane", xy=(-15, 14.8), xytext=(-76, 22.5),
                 arrowprops=dict(arrowstyle="->", color="#1e293b"), fontsize=7.5, fontweight="bold")
    ax2.set_xlim(-hw - 5, hw + 5)
    ax2.set_ylim(-1, 31)
    ax2.set_xlabel("X (mm)", fontsize=8.5)
    ax2.set_ylabel("Z Height (mm)", fontsize=8.5)
    ax2.set_title("Derived Vertical Stack-Up (Z = 0.0 to 28.5 mm)", fontsize=10, fontweight="bold", color="#0f172a")
    ax2.grid(True, linestyle=":", alpha=0.35)

    plt.tight_layout()
    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    fig.savefig(out_png, dpi=160, bbox_inches="tight")
    plt.close(fig)


if __name__ == "__main__":
    render_hero(os.path.join(os.path.dirname(_HERE), "site", "thumb.png"))
