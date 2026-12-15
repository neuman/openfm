# SPDX-License-Identifier: Apache-2.0
"""Sealed known-good control for project-local gate fm1.netlist_parity (Method Rule 5).

Reads ONLY its own sealed fixture board (selftest/assets/fm1_reference.kicad_pcb),
never the host's current design or ctx.params.
"""
from __future__ import annotations

import dataclasses
import os

from nopekit.models import Ledger

_ASSET = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "fm1_reference.kicad_pcb")


def known_good_parity(ctx):
    """Return a sealed GateContext pointing at the known-good FM-1 reference PCB."""
    return dataclasses.replace(ctx, params={"pcb_board": _ASSET}, ledger=Ledger())
