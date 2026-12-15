# SPDX-License-Identifier: Apache-2.0
"""Project-local studio 3D assembly viewgen for OpenFM-1.

Emits the full-color PBR OpenFM-1 assembly (realistic 6-layer ENIG KiCad PCB
with tracks, pads, vias, soldermask, silkscreen, and 203 placed 3D components,
translucent PETG shells, two-tone 95A TPU keymat, glowing 240x240 TFT screen,
and clean vertical Z-stack explode manifest) at order=5 so it serves as the
primary hero 3D view on both the Marketing and Engineering pages while keeping
cad-solid's watertight STL `assembly` view (order=10) intact for CAD locators.
"""
from __future__ import annotations

import os
import sys

from nopekit.models import View, ViewKind
from nopekit.site import ViewContext, viewgen

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_MODEL_DIR = os.path.join(_ROOT, "model")
if _MODEL_DIR not in sys.path:
    sys.path.insert(0, _MODEL_DIR)


@viewgen(
    id="openfm1_studio",
    kind=ViewKind.MODEL3D,
    title="OpenFM-1 Full Color Assembly",
    description=(
        "Full-color PBR assembly with realistic KiCad 6-layer ENIG PCB, "
        "203 placed components, translucent PETG shells, 95A TPU keymat, "
        "and vertical teardown explode."
    ),
    requires_python=["trimesh", "numpy", "manifold3d", "PIL"],
    requires_tools=["kicad-cli"],
    order=5,
)
def openfm1_studio(ctx: ViewContext) -> View | None:
    """Export the full-color studio PBR assembly GLB for the site 3D viewers."""
    from studio_glb import build_studio_glb

    root = ctx.root or _ROOT
    glb_path, meta = build_studio_glb(root)
    with open(glb_path, "rb") as fh:
        src = ctx.write_asset("openfm1_studio.glb", fh.read())

    return View(
        id="openfm1_studio",
        kind=ViewKind.MODEL3D,
        title="OpenFM-1 Full Color Assembly",
        description=(
            "Full-color PBR assembly with realistic KiCad 6-layer ENIG PCB, "
            "203 placed components, translucent PETG shells, 95A TPU keymat, "
            "and vertical teardown explode."
        ),
        src=src,
        meta={
            "nodes": meta["nodes"],
            "parts": meta["parts"],
            "explode": meta["explode"],
            "units": meta["units"],
            "frame": meta["frame"],
            "source": "model/studio_glb.py + build/pcb/openfm1.kicad_pcb",
        },
    )
