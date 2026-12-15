# SPDX-License-Identifier: Apache-2.0
"""Sealed negative control for project-local gate fm1.netlist_parity (Method Rule 5).

Reads ONLY its own sealed fixture board (selftest/assets/fm1_reference.kicad_pcb),
never the host's current design or ctx.params. Injects two classic FM-1
binary-incompatibility wiring bugs into an isolated copy under ctx.out_dir:
  1. Disconnects PA2 (LCD_BL_OE) from U_SR1 pin 13 (/OE).
  2. Swaps note key F3 (D_K0) from COL3 to COL0.

fm1.netlist_parity MUST FAIL on this fixture.
"""
from __future__ import annotations

import dataclasses
import os

import pcbnew
from nopekit.models import Ledger

_ASSET = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "fm1_reference.kicad_pcb")


def broken_pa2_and_matrix(ctx):
    """Mutate a copy of the sealed FM-1 reference PCB in ctx.out_dir and return a sealed GateContext."""
    board = pcbnew.LoadBoard(_ASSET)
    net_gnd = board.FindNet("GND")
    net_col0 = board.FindNet("COL0")

    for fp in board.GetFootprints():
        ref = fp.GetReference()
        if ref == "U_SR1":
            for pad in fp.Pads():
                if pad.GetNumber() == "13":
                    pad.SetNet(net_gnd)  # Bug 1: tie /OE to GND instead of PA2 (LCD_BL_OE)
        elif ref == "D_K0":
            for pad in fp.Pads():
                if pad.GetNumber() == "1":
                    pad.SetNet(net_col0)  # Bug 2: wrong matrix column on key F3

    os.makedirs(ctx.out_dir, exist_ok=True)
    bad_pcb = os.path.join(ctx.out_dir, "openfm1_broken_parity.kicad_pcb")
    pcbnew.SaveBoard(bad_pcb, board)

    return dataclasses.replace(ctx, params={"pcb_board": bad_pcb}, ledger=Ledger())
