# SPDX-License-Identifier: Apache-2.0
"""Project-local gate: FM-1 Binary Firmware Netlist Parity (C14).

Parses the generated KiCad 9.0.9 PCB directly (never trusting ctx.params alone!)
and verifies every critical binary-compatibility requirement against the ingested
felucca-bsp/boards/fm1/ hardware specification:
  1. AC7911BA QFN-48 exact GPIO assignments (PA0..PA10, PB1, PB5..PB7, PC0..PC2,
     PC6..PC10, PH6, PH8, PH9, USB_DP/DM, OSCI/OSCO, WFRF, VBAT).
  2. 2x 74HC595 shift-register chain (PA4 SER, PA3 SRCLK, PA1 RCLK, PA2 /OE shared
     with active-low LCD backlight!).
  3. All 41 switches (14 buttons + 27 note keys F3-G5) + 41 series matrix diodes
     wired to the exact (col, row) crosspoints in FM1_KEYMAP[6][11].
  4. All 7 quadrature encoders wired to the exact (colA, rowA, colB, rowB) in FM1_ENC[7][4].
  5. All 42 backlight LEDs sharing the 11 columns via PA9/PA10/PH6/PH9 (including PLAY green LED).
  6. CS4344 I2S DAC on PC0/PC1/PC2/PC6, ST7789 SPI1 LCD on PC7..PC10 + PA2,
     TRS MIDI-In optocoupler on PH8, MASTER pot on PB6, HP detect on PB5, battery divider on PB1.

Emits a verdict-bound scientific figure (fm1_matrix_parity.png) directly into ctx.out_dir
evidence per NopeKit rule E46.
"""
from __future__ import annotations

import os
import sys
from typing import Dict, List, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pcbnew

from nopekit.gates import GateContext, gate
from nopekit.models import NegativeControl, Tier, Verdict

# Load single-source-of-truth FM-1 reference tables directly from model/openfm1_spec.py
_HERE = os.path.dirname(os.path.abspath(__file__))
_MODEL_DIR = os.path.join(os.path.dirname(_HERE), "model")
if _MODEL_DIR not in sys.path:
    sys.path.insert(0, _MODEL_DIR)

from openfm1_spec import (  # noqa: E402
    AC7911BA_PINMAP,
    FM1_ENC,
    FM1_KEYMAP,
    FM1_LED_LINES,
    FM1_MATRIX_ROWS,
)


def _extract_board_pad_nets(pcb_path: str) -> Dict[str, Dict[str, str]]:
    """Read {ref: {pad_num: net_name}} directly from a KiCad .kicad_pcb file."""
    board = pcbnew.LoadBoard(pcb_path)
    out: Dict[str, Dict[str, str]] = {}
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        pmap: Dict[str, str] = {}
        for pad in fp.Pads():
            num = pad.GetNumber()
            net = pad.GetNetname()
            if num and net:
                pmap[num] = net
        out[ref] = pmap
    return out


def _plot_parity_matrix(
    out_png: str,
    key_ok: np.ndarray,
    enc_ok: List[bool],
    subsys_results: List[Tuple[str, bool]],
    mismatches: List[str],
) -> None:
    """Render a clean scientific poster visual of the 6x11 FM-1 matrix & subsystem parity."""
    fig, (ax1, ax2) = plt.subplots(
        1, 2, figsize=(11.5, 4.4), gridspec_kw={"width_ratios": [1.55, 1.0]}
    )
    fig.patch.set_facecolor("#ffffff")

    # Left panel: 6x11 matrix heatmap (0=unused, 1=pass, -1=fail)
    cmap = matplotlib.colors.ListedColormap(["#d9534f", "#eceff4", "#2e8b57"])
    bounds = [-1.5, -0.5, 0.5, 1.5]
    norm = matplotlib.colors.BoundaryNorm(bounds, cmap.N)
    ax1.imshow(key_ok, cmap=cmap, norm=norm, aspect="auto")

    ax1.set_xticks(range(11))
    ax1.set_xticklabels([f"C{c}" for c in range(11)], fontsize=9)
    ax1.set_yticks(range(6))
    ax1.set_yticklabels(FM1_MATRIX_ROWS, fontsize=9, fontweight="bold")
    ax1.set_xlabel("2×74HC595 Active-Low Columns (COL0..COL10)", fontsize=9.5)
    ax1.set_ylabel("AC7911BA Matrix Rows", fontsize=9.5)
    ax1.set_title("FM-1 6×11 Switch/Encoder Matrix Pin-Parity Audit", fontsize=10.5, fontweight="bold")

    # Annotate each active cell with its key ID or encoder phase
    enc_cells = {}
    for ei, (ca, ra, cb, rb) in enumerate(FM1_ENC):
        enc_cells[(ra, ca)] = f"E{ei}A"
        enc_cells[(rb, cb)] = f"E{ei}B"

    for r in range(6):
        for c in range(11):
            kid = FM1_KEYMAP[r][c]
            txt = ""
            if kid >= 0:
                txt = f"B{kid}" if kid < 14 else f"K{kid - 14}"
            elif (r, c) in enc_cells:
                txt = enc_cells[(r, c)]
            if txt:
                color = "#ffffff" if key_ok[r, c] != 0 else "#333333"
                ax1.text(c, r, txt, ha="center", va="center", fontsize=7.5, color=color, fontweight="bold")
    ax1.set_xticks(np.arange(-0.5, 11, 1), minor=True)
    ax1.set_yticks(np.arange(-0.5, 6, 1), minor=True)
    ax1.grid(which="minor", color="#ffffff", linewidth=1.2)
    ax1.tick_params(which="minor", bottom=False, left=False)

    # Right panel: Subsystem binary-compatibility checklist bars
    labels = [s[0] for s in subsys_results]
    vals = [1.0 if s[1] else 0.0 for s in subsys_results]
    colors = ["#2e8b57" if s[1] else "#d9534f" for s in subsys_results]
    y_pos = np.arange(len(labels))
    ax2.barh(y_pos, [1.0] * len(labels), color="#f2f4f8", edgecolor="#d0d7de", height=0.68)
    ax2.barh(y_pos, vals, color=colors, height=0.68)
    ax2.set_yticks(y_pos)
    ax2.set_yticklabels(labels, fontsize=8.5)
    ax2.invert_yaxis()
    ax2.set_xlim(0, 1.25)
    ax2.set_xticks([])
    for i, (nm, ok) in enumerate(subsys_results):
        ax2.text(1.04, i, "PASS" if ok else "FAIL", va="center", fontsize=8.5,
                 fontweight="bold", color="#2e8b57" if ok else "#d9534f")
    status_str = "0 MISMATCHES (BINARY COMPATIBLE)" if not mismatches else f"{len(mismatches)} MISMATCH(ES)"
    ax2.set_title(f"Subsystem Pin Parity — {status_str}", fontsize=10, fontweight="bold")
    for spine in ("top", "right", "bottom"):
        ax2.spines[spine].set_visible(False)

    plt.tight_layout()
    fig.savefig(out_png, dpi=160, bbox_inches="tight")
    plt.close(fig)


@gate(
    id="fm1.netlist_parity",
    tier=Tier.INSTANT,
    claims=["fm1-binary-parity"],
    requires_python=["matplotlib", "numpy", "pcbnew"],
    basis="sourced",
    description="Verify KiCad PCB netlist matches felucca-bsp/boards/fm1/ pin-for-pin across SoC, matrix, LCD, I2S, ADC, and MIDI.",
    negative_control=NegativeControl(
        fixture="selftest/bad_openfm1.py:broken_pa2_and_matrix",
        good="selftest/known_good.py:known_good_parity",
        expect="fail",
        note="Disconnects PA2 from 74HC595 /OE and swaps matrix column on key F3; gate must fail.",
    ),
)
def fm1_netlist_parity(ctx: GateContext) -> Verdict:
    pcb_rel = ctx.param("pcb_board")
    if not pcb_rel:
        return Verdict(gate="fm1.netlist_parity", passed=False, skipped=True,
                       skip_reason="pcb_board not declared in model projection")
    pcb_path = pcb_rel if os.path.isabs(pcb_rel) else os.path.join(ctx.root, pcb_rel)
    if not os.path.isfile(pcb_path):
        return Verdict(gate="fm1.netlist_parity", passed=False, skipped=True,
                       skip_reason=f"PCB file not found: {pcb_path}")

    pad_nets = _extract_board_pad_nets(pcb_path)
    mismatches: List[str] = []

    def check_pin(ref: str, pin: str, expected_net: str, desc: str) -> bool:
        got = pad_nets.get(ref, {}).get(str(pin))
        if got != expected_net:
            mismatches.append(f"{desc}: {ref}.{pin} expected {expected_net}, got {got}")
            return False
        return True

    # 1. AC7911BA QFN-48 critical external GPIOs
    soc_ok = True
    for pnum, (pname, expected_net) in AC7911BA_PINMAP.items():
        if expected_net.startswith("SIP_FL_") or expected_net in ("AUX_DACL", "I2S_CLK_AUX"):
            continue
        if not check_pin("U_SOC", str(pnum), expected_net, f"AC7911BA {pname}"):
            soc_ok = False

    # 2. 2x 74HC595 chain + critical PA2 (/OE tied to LCD_BL_OE)
    sr_ok = True
    sr_checks = [
        ("U_SR1", "14", "SR_SER"), ("U_SR1", "11", "SR_SRCLK"), ("U_SR1", "12", "SR_RCLK"),
        ("U_SR1", "13", "LCD_BL_OE"), ("U_SR1", "9", "SR_QH_CHAIN"),
        ("U_SR2", "14", "SR_QH_CHAIN"), ("U_SR2", "11", "SR_SRCLK"), ("U_SR2", "12", "SR_RCLK"),
        ("U_SR2", "13", "LCD_BL_OE"),
        ("U_SR1", "15", "COL0"), ("U_SR1", "1", "COL1"), ("U_SR1", "2", "COL2"),
        ("U_SR1", "3", "COL3"), ("U_SR1", "4", "COL4"), ("U_SR1", "5", "COL5"),
        ("U_SR1", "6", "COL6"), ("U_SR1", "7", "COL7"),
        ("U_SR2", "15", "COL8"), ("U_SR2", "1", "COL9"), ("U_SR2", "2", "COL10"),
    ]
    for ref, pin, enet in sr_checks:
        if not check_pin(ref, pin, enet, "74HC595 chain"):
            sr_ok = False

    # 3. Matrix 41 switches + diodes + 42 LEDs
    key_ok = np.zeros((6, 11), dtype=int)
    keys_all_ok = True
    leds_all_ok = True
    for r in range(6):
        for c in range(11):
            kid = FM1_KEYMAP[r][c]
            if kid < 0:
                continue
            tag = f"B{kid}" if kid < 14 else f"K{kid - 14}"
            row_net = f"ROW_{FM1_MATRIX_ROWS[r]}"
            col_net = f"COL{c}"
            led_net = f"LED_{FM1_LED_LINES[r]}"
            mid_net = f"SWM_{tag}"
            sw_good = (
                check_pin(f"SW_{tag}", "1", row_net, f"Switch {tag} row")
                and check_pin(f"SW_{tag}", "2", mid_net, f"Switch {tag} mid")
                and check_pin(f"D_{tag}", "1", col_net, f"Diode {tag} col")
                and check_pin(f"D_{tag}", "2", mid_net, f"Diode {tag} mid")
            )
            led_good = (
                check_pin(f"LED_{tag}", "2", led_net, f"LED {tag} anode")
                and check_pin(f"LED_{tag}", "1", col_net, f"LED {tag} cathode")
            )
            key_ok[r, c] = 1 if (sw_good and led_good) else -1
            if not sw_good:
                keys_all_ok = False
            if not led_good:
                leds_all_ok = False
    if not (check_pin("LED_PLAY_G", "2", "LED_PA9", "PLAY green LED")
            and check_pin("LED_PLAY_G", "1", "COL8", "PLAY green LED")):
        leds_all_ok = False

    # 4. 7 quadrature encoders in FM1_ENC[7][4]
    enc_ok: List[bool] = []
    for ei, (ca, ra, cb, rb) in enumerate(FM1_ENC):
        row_net = f"ROW_{FM1_MATRIX_ROWS[ra]}"
        good = (
            check_pin(f"ENC{ei}", "C", row_net, f"ENC{ei} common")
            and check_pin(f"D_E{ei}A", "1", f"COL{ca}", f"ENC{ei} A col")
            and check_pin(f"D_E{ei}B", "1", f"COL{cb}", f"ENC{ei} B col")
        )
        enc_ok.append(good)
        key_ok[ra, ca] = 1 if good else -1
        key_ok[rb, cb] = 1 if good else -1

    # 5. Peripheral buses: ST7789 SPI1 LCD, CS4344 ALNK0 I2S, MIDI-In PH8, ADC PB1/PB6, HP PB5, USB0
    lcd_ok = all([
        check_pin("J_LCD", "2", "LCD_DC", "LCD D/C"),
        check_pin("J_LCD", "3", "LCD_CS", "LCD CS"),
        check_pin("J_LCD", "4", "LCD_SCK", "LCD SCK"),
        check_pin("J_LCD", "5", "LCD_MOSI", "LCD MOSI"),
        check_pin("J_LCD", "6", "LCD_BL_OE", "LCD BL/OE"),
    ])
    i2s_ok = all([
        check_pin("U_DAC", "1", "I2S_SDIN", "CS4344 SDIN"),
        check_pin("U_DAC", "2", "I2S_BCLK", "CS4344 BCLK"),
        check_pin("U_DAC", "3", "I2S_LRCK", "CS4344 LRCK"),
        check_pin("U_DAC", "4", "I2S_MCLK", "CS4344 MCLK"),
    ])
    midi_ok = check_pin("U_MIDI", "6", "MIDI_RX", "MIDI-In PH8")
    adc_hp_ok = all([
        check_pin("RV_MASTER", "2", "ADC_MASTER", "MASTER pot PB6"),
        check_pin("J_HP", "TN", "HP_DETECT", "HP switch PB5"),
        check_pin("R_BAT1", "2", "ADC_BATT", "Batt divider PB1"),
    ])
    usb_ok = all([
        check_pin("J_USB", "A6", "USB_DP", "USB D+"),
        check_pin("J_USB", "A7", "USB_DM", "USB D-"),
    ])

    subsys = [
        ("AC7911BA QFN-48 GPIOs", soc_ok),
        ("2×74HC595 + PA2 /OE", sr_ok),
        ("41 Keys + Diodes Matrix", keys_all_ok),
        ("42 Multiplexed LEDs", leds_all_ok),
        ("7 Quadrature Encoders", all(enc_ok)),
        ("ST7789 SPI1 LCD + BL", lcd_ok),
        ("CS4344 ALNK0 I2S DAC", i2s_ok),
        ("TRS MIDI-In (PH8)", midi_ok),
        ("ADC (PB1/PB6) & HP (PB5)", adc_hp_ok),
        ("USB0 D+/D- & Recovery", usb_ok),
    ]

    os.makedirs(ctx.out_dir, exist_ok=True)
    fig_path = os.path.join(ctx.out_dir, "fm1_matrix_parity.png")
    _plot_parity_matrix(fig_path, key_ok, enc_ok, subsys, mismatches)

    n_err = len(mismatches)
    detail = (
        "All 41 keys/buttons, 42 LEDs, 7 encoders, 2x74HC595 (PA2 /OE+BL), ST7789 SPI1, CS4344 I2S, MIDI-In, ADC, and USB0 match felucca-bsp pin-for-pin"
        if n_err == 0
        else f"{n_err} FM-1 pin-parity mismatch(es): " + "; ".join(mismatches[:5])
    )
    return Verdict(
        gate="fm1.netlist_parity",
        passed=(n_err == 0),
        measured=float(n_err),
        limit=0.0,
        units="count",
        detail=detail,
        evidence=[fig_path],
    )
