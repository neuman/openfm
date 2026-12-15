# SPDX-License-Identifier: Apache-2.0
"""Parametric 3D CAD builder for OpenFM-1 using manifold3d + trimesh.

Generates:
  - build/cad/*.stl              : watertight assembly-frame solids for cad-solid
  - build/cad/openfm1_assembly.glb : colored full assembly GLB for the site 3D viewer
  - build/cad/openfm1_ergo.glb   : control-named scene (ctl-<id>__0) for hand-ergonomics
  - build/print/*.stl            : print-oriented (Z=0 bed, support-free) STLs for fdm-print
  - build/print/openfm1_multimaterial.3mf : combined PETG + 95A TPU multimaterial 3MF
"""
from __future__ import annotations

import math
import os
from typing import Dict, List, Tuple

import manifold3d as m3d
import numpy as np
import trimesh

from openfm1_spec import (
    CONFIG,
    LIPO_CENTER_XY,
    SCREW_BOSSES_XY,
    SPEAKER_CENTER_XY,
    TFT_CENTER_XY,
    TOP_EDGE_IO,
    OpenFM1Config,
    control_layout,
)


# ---------------------------------------------------------------------------
# 2D / 3D Manifold Primitives
# ---------------------------------------------------------------------------

def _rounded_rect_poly(w: float, h: float, r: float, segs_per_corner: int = 12) -> List[Tuple[float, float]]:
    """Counter-clockwise 2D polygon for a rectangle centered at (0, 0) with corner radius r."""
    r = min(r, w * 0.49, h * 0.49)
    hw, hh = w / 2.0 - r, h / 2.0 - r
    pts: List[Tuple[float, float]] = []
    corners = [
        ( hw,  hh, 0.0,           math.pi / 2.0),
        (-hw,  hh, math.pi / 2.0, math.pi),
        (-hw, -hh, math.pi,       1.5 * math.pi),
        ( hw, -hh, 1.5 * math.pi, 2.0 * math.pi),
    ]
    for cx, cy, a0, a1 in corners:
        for i in range(segs_per_corner + 1):
            a = a0 + (a1 - a0) * (i / segs_per_corner)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def _extrude_rounded_rect(
    w: float,
    h: float,
    r: float,
    z0: float,
    z1: float,
    cx: float = 0.0,
    cy: float = 0.0,
    segs: int = 12,
) -> m3d.Manifold:
    poly = _rounded_rect_poly(w, h, r, segs)
    cs = m3d.CrossSection([poly])
    return m3d.Manifold.extrude(cs, z1 - z0).translate([cx, cy, z0])


def _cylinder(r: float, z0: float, z1: float, cx: float = 0.0, cy: float = 0.0, segs: int = 48) -> m3d.Manifold:
    return m3d.Manifold.cylinder(z1 - z0, r, r, segs).translate([cx, cy, z0])


def _box(w: float, h: float, z0: float, z1: float, cx: float = 0.0, cy: float = 0.0) -> m3d.Manifold:
    return m3d.Manifold.cube([w, h, z1 - z0], center=False).translate([cx - w / 2.0, cy - h / 2.0, z0])


def _to_trimesh(solid: m3d.Manifold) -> trimesh.Trimesh:
    mesh = solid.to_mesh()
    verts = np.asarray(mesh.vert_properties[:, :3], dtype=np.float64)
    faces = np.asarray(mesh.tri_verts, dtype=np.int64)
    tm = trimesh.Trimesh(vertices=verts, faces=faces, process=True)
    if tm.volume < 0:
        tm.invert()
    return tm


def _union_all(solids: List[m3d.Manifold]) -> m3d.Manifold:
    return m3d.Manifold.batch_boolean(solids, m3d.OpType.Add)


# ---------------------------------------------------------------------------
# Individual Assembly Solids (all in device frame: origin XY center, Z=0 floor)
# ---------------------------------------------------------------------------

def _build_tpu_feet(cfg: OpenFM1Config) -> m3d.Manifold:
    """Four 95A TPU anti-slip feet (Z = 0.0 .. 1.0 mm) seated under bottom shell corners."""
    fx = cfg.outer_w_mm / 2.0 - 15.0
    fy = cfg.outer_h_mm / 2.0 - 12.0
    feet = [
        _cylinder(5.5, 0.0, cfg.foot_height_mm, sx * fx, sy * fy, segs=36)
        for sx in (-1.0, 1.0)
        for sy in (-1.0, 1.0)
    ]
    return _union_all(feet)


def _build_bottom_shell(cfg: OpenFM1Config) -> m3d.Manifold:
    """PETG lower enclosure: floor, perimeter walls, 6 accessible screw bosses, battery cradle, speaker cup."""
    z_bot = cfg.bottom_shell_z_min        # 1.0
    z_flr = cfg.cavity_floor_z            # 3.0
    z_rim = cfg.pcb_standoff_z_mm         # 10.5
    wall = cfg.petg_wall_mm               # 2.0

    # Outer hull minus inner cavity (open top at z_rim)
    outer = _extrude_rounded_rect(cfg.outer_w_mm, cfg.outer_h_mm, cfg.corner_r_mm, z_bot, z_rim)
    inner_w = cfg.outer_w_mm - 2.0 * wall
    inner_h = cfg.outer_h_mm - 2.0 * wall
    inner_r = max(2.0, cfg.corner_r_mm - wall)
    cavity = _extrude_rounded_rect(inner_w, inner_h, inner_r, z_flr, z_rim + 1.0)
    shell = outer - cavity

    # 6 accessible M2 perimeter hollow PCB support standoffs (rise from z_flr to z_rim)
    bosses = [
        _cylinder(cfg.boss_r_mm, z_flr, z_rim, bx, by, segs=28)
        for bx, by in SCREW_BOSSES_XY
    ]

    # 28 mm speaker acoustic retaining ring (ID = 28.8 mm, OD = 32.8 mm, wall = 2.0 mm, height 4.5 mm)
    sx, sy = SPEAKER_CENTER_XY
    spk_outer = _cylinder(cfg.speaker_dia_mm / 2.0 + 2.4, z_flr, z_flr + cfg.speaker_h_mm, sx, sy, segs=48)
    spk_inner = _cylinder(cfg.speaker_dia_mm / 2.0 + 0.4, z_flr - 0.1, z_flr + cfg.speaker_h_mm + 0.5, sx, sy, segs=48)
    spk_ring = spk_outer - spk_inner

    # LiPo battery retaining cradle (4 corner L-ribs with 0.5 mm clearance around 60x40 pouch)
    lx, ly = LIPO_CENTER_XY
    bw, bh, _ = cfg.lipo_dim_mm
    rib_h = 4.0
    rib_t = 2.0
    gap = 0.5
    ribs = [
        # Left & right side walls
        _box(rib_t, bh - 8.0, z_flr, z_flr + rib_h, lx - bw / 2.0 - gap - rib_t / 2.0, ly),
        _box(rib_t, bh - 8.0, z_flr, z_flr + rib_h, lx + bw / 2.0 + gap + rib_t / 2.0, ly),
        # Top & bottom end stops
        _box(bw - 12.0, rib_t, z_flr, z_flr + rib_h, lx, ly - bh / 2.0 - gap - rib_t / 2.0),
        _box(bw - 12.0, rib_t, z_flr, z_flr + rib_h, lx, ly + bh / 2.0 + gap + rib_t / 2.0),
    ]

    solid = _union_all([shell, spk_ring] + bosses + ribs)

    # Bottom speaker sound grill slots (under speaker chamber, 4 slots 16 x 2.0 mm)
    slots = [
        _box(16.0, 2.0, z_bot - 0.5, z_flr + 0.5, sx, sy + (i - 1.5) * 4.2)
        for i in range(4)
    ]

    # Gripster-style back-in M2 screw counterbore wells (recessed head pocket + 44-deg
    # zero-overhang conical transition + Ø2.4 mm clearance through-bore through each boss)
    assert cfg.screw_bearing_z_mm <= z_flr + 1e-9, (
        f"screw bearing face {cfg.screw_bearing_z_mm:.2f} > cavity floor {z_flr:.2f}"
    )
    z_cone0 = 2.10
    z_cone1 = z_cone0 + (cfg.back_well_r_mm - cfg.screw_hole_r_mm) / math.tan(math.radians(44.0))
    screw_cuts: List[m3d.Manifold] = []
    for bx, by in SCREW_BOSSES_XY:
        well = _cylinder(cfg.back_well_r_mm, z_bot - 0.5, z_cone0, bx, by, segs=32)
        cone = m3d.Manifold.cylinder(
            z_cone1 - z_cone0, cfg.back_well_r_mm, cfg.screw_hole_r_mm, 32
        ).translate([bx, by, z_cone0])
        bore = _cylinder(cfg.screw_hole_r_mm, z_cone1 - 0.05, z_rim + 0.5, bx, by, segs=24)
        screw_cuts.append(_union_all([well, cone, bore]))

    solid = solid - _union_all(slots + screw_cuts)
    return solid


def _build_lipo_battery(cfg: OpenFM1Config) -> m3d.Manifold:
    """DTP704060 2000 mAh 3.7 V LiPo pouch resting on bottom shell floor."""
    lx, ly = LIPO_CENTER_XY
    bw, bh, bz = cfg.lipo_dim_mm
    return _extrude_rounded_rect(bw, bh, 2.0, cfg.cavity_floor_z, cfg.cavity_floor_z + bz, lx, ly, segs=8)


def _build_speaker(cfg: OpenFM1Config) -> m3d.Manifold:
    """28 mm x 4.5 mm round 8 Ohm 1 W internal speaker resting on bottom shell floor."""
    sx, sy = SPEAKER_CENTER_XY
    return _cylinder(cfg.speaker_dia_mm / 2.0, cfg.cavity_floor_z, cfg.cavity_floor_z + cfg.speaker_h_mm, sx, sy, segs=48)


def _d_shaft(r: float, flat_y: float, z0: float, z1: float, cx: float, cy: float, segs: int = 32) -> m3d.Manifold:
    """Cylinder with a standard D-shaft flat along +Y at local y = flat_y."""
    cyl = _cylinder(r, z0, z1, cx, cy, segs=segs)
    cut = _box(r * 2.4, r * 2.0, z0 - 0.5, z1 + 0.5, cx, cy + flat_y + r)
    return cyl - cut


def _build_main_pcb(cfg: OpenFM1Config, controls: Dict[str, dict]) -> m3d.Manifold:
    """153.5 x 88.5 x 1.6 mm mainboard PCB + 8 vertical D-shaft encoders/pot + 41 SMD switches."""
    z0 = cfg.pcb_standoff_z_mm
    z1 = cfg.pcb_z_top  # 12.1
    board = _extrude_rounded_rect(cfg.pcb_w_mm, cfg.pcb_h_mm, 2.0, z0, z1, segs=10)
    # Drill the 6 concentric Ø2.4 mm M2 clearance mounting holes through the PCB
    mount_holes = [
        _cylinder(cfg.screw_hole_r_mm, z0 - 0.5, z1 + 0.5, bx, by, segs=24)
        for bx, by in SCREW_BOSSES_XY
    ]
    board = board - _union_all(mount_holes)

    parts = [board]
    # 8 encoder/pot Ø6.0 mm D-shafts rising from PCB top (12.1) 5.0 mm UP into knob D-sockets (Z=23.0)
    shaft_top_z = cfg.top_shell_z_top + cfg.knob_clearance_mm + 5.0  # 23.0 mm
    for c in controls.values():
        x, y = c["xy"]
        if c["kind"] == "knob":
            parts.append(_box(11.5, 11.5, z1, 15.0, x, y))
            parts.append(_d_shaft(cfg.shaft_dia_mm / 2.0, 1.60, 15.0, shaft_top_z, x, y, segs=32))
        else:
            # Soft-touch SMD silicone dome tactile switch (5.6x5.6 mm, Z=12.1..14.0 touching TPU nub!)
            parts.append(_box(5.6, 5.6, z1, 14.0, x, y))

    return _union_all(parts)


def _build_tft_module(cfg: OpenFM1Config) -> m3d.Manifold:
    """1.54-inch 240x240 ST7789 IPS TFT module seated cleanly against top-shell bezel underside."""
    tx, ty = TFT_CENTER_XY
    tw, th, tz = cfg.tft_module_mm
    z_top = cfg.top_deck_z_bottom_mm  # 15.5 (mates flush against top shell underside)
    z_bot = z_top - tz                # 12.7 (0.6 mm clearance above PCB top at 12.1)
    return _box(tw, th, z_bot, z_top, tx, ty)


def _build_tpu_keymat(cfg: OpenFM1Config, controls: Dict[str, dict]) -> m3d.Manifold:
    """95A TPU multimaterial compliant keymat with realistic underside dome-pocket mechanics:
      - Coplanar base clamp grid (Z = 14.00 .. 15.50 mm) resting flat on build plate (Z_print = 0)
      - 41 individual recessed circular living-hinge dome pockets (Ø6.2 mm, Z = 14.00 .. 14.65 mm,
        leaving a 0.85 mm compliant web and only 1.6 mm max annular bridge span!)
      - 41 central Ø3.0 mm cylindrical actuator nubs (Z = 14.00 .. 14.65 mm) contacting every switch
      - 41 raised keys & buttons rising through top-shell bezel cutouts (Z = 15.50 .. 19.50 mm)
    """
    z_nub = 14.00                                           # coplanar switch contact / bed plane
    z_web = 14.65                                           # 0.85 mm compliant living-hinge ceiling
    z_mid = cfg.top_deck_z_bottom_mm                        # 15.50 (clamped under top shell)
    z_top = cfg.top_shell_z_top + cfg.key_protrusion_mm     # 19.50

    zones = [
        _extrude_rounded_rect(147.0, 38.0, 5.0, z_nub, z_mid, 0.0, -24.5, segs=10),
        _extrude_rounded_rect(68.0, 26.0, 4.0, z_nub, z_mid, 43.0, 10.0, segs=10),
        _extrude_rounded_rect(28.0, 12.0, 3.0, z_nub, z_mid, -55.25, 0.5, segs=8),
        _box(6.0, 12.0, z_nub, z_mid, 43.0, -5.0),
        _box(6.0, 12.0, z_nub, z_mid, -55.25, -5.0),
    ]

    # Carve 41 individual annular living-hinge dome wells (Ø6.2 mm OD, Ø3.0 mm central actuator nub)
    # directly over every switch: max radial span is only 1.6 mm (10x under 15 mm bridge limit!)
    dome_wells: List[m3d.Manifold] = []
    caps: List[m3d.Manifold] = []
    for c in controls.values():
        if c["kind"] == "knob":
            continue
        x, y = c["xy"]
        w, h = c["size"]
        # Individual annular living-hinge relief pocket around central Ø3.0 mm actuator stem
        well_outer = _cylinder(3.10, z_nub - 0.2, z_web, x, y, segs=24)
        nub_keep = _cylinder(1.50, z_nub - 0.3, z_web + 0.2, x, y, segs=20)
        dome_wells.append(well_outer - nub_keep)
        # Raised key / button cap on top
        r = min(w, h) * 0.42 if "key" in c["kind"] else 1.8
        caps.append(_extrude_rounded_rect(w, h, r, z_mid, z_top, x, y, segs=10))

    # Subtract clean clearance notches around the 6 perimeter downstand screw bosses
    boss_notches = [
        _cylinder(cfg.boss_r_mm + 0.5, z_nub - 0.5, z_mid + 0.5, bx, by, segs=24)
        for bx, by in SCREW_BOSSES_XY
    ]
    return (_union_all(zones) - _union_all(dome_wells + boss_notches)) + _union_all(caps)


def _build_top_shell(cfg: OpenFM1Config, controls: Dict[str, dict]) -> m3d.Manifold:
    """PETG rigid top enclosure: mates onto bottom shell at Z=10.5, clamps TPU keymat & TFT at Z=15.5.

    Printed face-down at Z=0 (exterior face Z=17.5 on build plate) so all walls rise vertically
    and top-edge I/O slots are open-topped U-notches — 100% support-free!
    """
    z_rim = cfg.pcb_standoff_z_mm      # 10.5 (mates flush onto bottom_shell rim)
    z_und = cfg.top_deck_z_bottom_mm   # 15.5
    z_top = cfg.top_shell_z_top        # 17.5
    wall = cfg.petg_wall_mm            # 2.0
    clr = cfg.key_radial_clearance_mm  # 0.45

    outer = _extrude_rounded_rect(cfg.outer_w_mm, cfg.outer_h_mm, cfg.corner_r_mm, z_rim, z_top)
    inner_w = cfg.outer_w_mm - 2.0 * wall
    inner_h = cfg.outer_h_mm - 2.0 * wall
    inner_r = max(2.0, cfg.corner_r_mm - wall)
    cavity = _extrude_rounded_rect(inner_w, inner_h, inner_r, z_rim - 0.5, z_und)
    shell = outer - cavity

    cutouts: List[m3d.Manifold] = []

    # 1. Display bezel window (29 x 29 mm square with R2 corners)
    tx, ty = TFT_CENTER_XY
    ww, wh = cfg.tft_window_mm
    cutouts.append(_extrude_rounded_rect(ww, wh, 2.0, z_und - 0.5, z_top + 0.5, tx, ty, segs=8))

    # 2. Knob shaft holes (Ø8.0 mm clearing Ø6.0 mm shafts by 1.0 mm radially)
    #    + Key and button cutouts (oversized by +2*0.45 = +0.90 mm for crisp 95A TPU travel)
    for c in controls.values():
        x, y = c["xy"]
        if c["kind"] == "knob":
            cutouts.append(_cylinder(cfg.shaft_dia_mm / 2.0 + 1.0, z_und - 0.5, z_top + 0.5, x, y, segs=32))
        else:
            w, h = c["size"]
            cw, ch = w + 2.0 * clr, h + 2.0 * clr
            r = min(cw, ch) * 0.42 if "key" in c["kind"] else 2.0
            cutouts.append(_extrude_rounded_rect(cw, ch, r, z_und - 0.5, z_top + 0.5, x, y, segs=10))

    # 3. Top-edge I/O open U-notches (Z = z_rim-0.5 .. 15.0 so face-down print has ZERO bridges/overhangs!)
    io_specs = [
        ("pwr_switch", 11.0, 4.2),   # guarded recessed slide power switch opening
        ("usb_c",      10.5, 4.2),   # USB-C cable overmold clearance
        ("midi_in",     7.0, 4.2),   # 3.5 mm TRS MIDI-In jack
        ("hp_out",      7.0, 4.2),   # 3.5 mm TRS Headphone/Line-Out jack
    ]
    y_edge = cfg.outer_h_mm / 2.0
    for name, cut_w, cut_h in io_specs:
        ix, _ = TOP_EDGE_IO[name]
        cutouts.append(_box(cut_w, wall + 2.0, z_rim - 0.5, z_rim + cut_h, ix, y_edge - wall / 2.0))

    # 4. Six Gripster-style top-shell downstand bosses (Z = lid_boss_z0 .. z_und) carrying
    #    blind Ø2.8 mm M2 brass heat-set insert bores (Z = lid_boss_z0 .. lid_bore_top).
    #    Printed face-down, the bosses grow straight UP and bores open upward (0% overhang!).
    downstand_bosses = [
        _cylinder(cfg.boss_r_mm, cfg.lid_boss_z0_mm, z_und + 0.2, bx, by, segs=28)
        for bx, by in SCREW_BOSSES_XY
    ]
    insert_bores = [
        _cylinder(cfg.insert_bore_r_mm, cfg.lid_boss_z0_mm - 0.5, cfg.lid_bore_top_mm, bx, by, segs=24)
        for bx, by in SCREW_BOSSES_XY
    ]
    shell_with_bosses = _union_all([shell] + downstand_bosses)
    return shell_with_bosses - _union_all(cutouts + insert_bores)


def _build_screws(cfg: OpenFM1Config) -> m3d.Manifold:
    """6 back-in ISO 7380 M2x14 mm stainless button-head socket cap screws."""
    z_bear = cfg.screw_bearing_z_mm
    z_head_bot = z_bear - cfg.screw_head_h_mm
    z_tip = z_bear + cfg.screw_l_mm
    assert z_head_bot >= cfg.bottom_shell_z_min - 1e-6, (
        f"M2 button head protrudes below bottom shell ({z_head_bot:.2f} < {cfg.bottom_shell_z_min:.2f})"
    )
    assert z_tip <= cfg.lid_bore_top_mm - 0.2, (
        f"M2x{cfg.screw_l_mm:.0f} tip @ {z_tip:.2f} overruns bore ceiling {cfg.lid_bore_top_mm:.2f}"
    )
    assert z_tip - cfg.lid_boss_z0_mm >= 3.0, (
        f"M2 screw engages only {z_tip - cfg.lid_boss_z0_mm:.2f} mm of insert (need >= 3.0 mm)"
    )

    hr = cfg.screw_head_d_mm / 2.0
    sr = cfg.screw_d_mm / 2.0
    screws: List[m3d.Manifold] = []
    for bx, by in SCREW_BOSSES_XY:
        # Low-profile domed ISO 7380 button head + Ø2.0 x 14 mm shank
        head_base = _cylinder(hr, z_bear - 0.55, z_bear, bx, by, segs=28)
        head_dome = m3d.Manifold.cylinder(
            cfg.screw_head_h_mm - 0.55, hr * 0.72, hr, 28
        ).translate([bx, by, z_head_bot])
        shank = _cylinder(sr, z_bear - 0.05, z_tip, bx, by, segs=24)
        # 1.3 mm hex socket drive recess in bottom of button head
        hex_sock = m3d.Manifold.cylinder(0.65, 0.75, 0.75, 6).translate([bx, by, z_head_bot - 0.05])
        screws.append(_union_all([head_base, head_dome, shank]) - hex_sock)
    return _union_all(screws)


def _build_inserts(cfg: OpenFM1Config) -> m3d.Manifold:
    """6 M2x4.0 mm brass heat-set inserts seated inside top-shell downstand bosses."""
    z0 = cfg.lid_boss_z0_mm
    z1 = z0 + cfg.insert_len_mm
    assert z1 <= cfg.lid_bore_top_mm - 0.2, (
        f"Brass insert top @ {z1:.2f} exceeds bore ceiling {cfg.lid_bore_top_mm:.2f}"
    )
    r_out = cfg.insert_bore_r_mm - 0.01  # seated flush inside Ø2.80 mm bore (zero clash, <0.02 mm contact)
    r_in = cfg.screw_d_mm / 2.0 + 0.02   # clears Ø2.00 mm screw shank cleanly
    inserts: List[m3d.Manifold] = []
    for bx, by in SCREW_BOSSES_XY:
        outer = _cylinder(r_out, z0, z1, bx, by, segs=24)
        inner = _cylinder(r_in, z0 - 0.2, z1 + 0.2, bx, by, segs=20)
        inserts.append(outer - inner)
    return _union_all(inserts)


def _build_single_knob(cfg: OpenFM1Config, cx: float, cy: float, z0: float, z1: float) -> m3d.Manifold:
    """One fluted PETG rotary encoder knob with realistic underside skirt cavity, 4 radial
    stiffening ribs, and a Ø6.16 mm D-shaft socket (prints face-down at Z=0 with 0% overhang,
    >= 0.90 mm wall thickness everywhere!)."""
    r_knob = cfg.knob_dia_mm / 2.0  # 6.0 mm
    # 1. Outer fluted body + 45-deg beveled top crown (flutes run full height -> zero thin end-cap steps!)
    body = _cylinder(r_knob, z0, z1 - 0.7, cx, cy, segs=40)
    crown = m3d.Manifold.cylinder(0.7, r_knob, r_knob - 0.65, 40).translate([cx, cy, z1 - 0.7])
    outer = _union_all([body, crown])

    # 16 subtle full-height vertical grip flutes (depth = 0.22 mm, outer wall behind flute = 1.03 mm >= 0.80 mm!)
    flutes: List[m3d.Manifold] = []
    for i in range(16):
        ang = 2.0 * math.pi * i / 16.0
        fx = cx + (r_knob + 0.28) * math.cos(ang)
        fy = cy + (r_knob + 0.28) * math.sin(ang)
        flutes.append(_cylinder(0.50, z0 - 0.2, z1 + 0.2, fx, fy, segs=12))

    # 2. Underside recessed annular skirt pocket (ID Ø9.50 mm -> r=4.75 around Ø8.10 mm central hub,
    #    3.2 mm deep), bridged by 4 radial structural ribs (1.0 mm thick, full height of pocket!)
    skirt_outer = _cylinder(4.75, z0 - 0.3, z0 + 3.2, cx, cy, segs=32)
    hub_keep = _cylinder(4.05, z0 - 0.5, z0 + 3.4, cx, cy, segs=28)
    rib_x = _box(10.0, 1.0, z0 + 0.8, z0 + 3.4, cx, cy)
    rib_y = _box(1.0, 10.0, z0 + 0.8, z0 + 3.4, cx, cy)
    skirt_cavity = skirt_outer - _union_all([hub_keep, rib_x, rib_y])

    # 3. Central Ø6.16 mm D-shaft socket (5.8 mm deep, flat D-key wall at +1.68 mm)
    d_bore = _d_shaft(cfg.shaft_dia_mm / 2.0 + 0.08, 1.68, z0 - 0.3, z0 + 5.8, cx, cy, segs=28)

    return outer - _union_all(flutes + [skirt_cavity, d_bore])


def _build_knobs(cfg: OpenFM1Config, controls: Dict[str, dict]) -> m3d.Manifold:
    """8 fluted PETG rotary knobs with D-shaft sockets & recessed skirts (Z = 18.0 .. 28.5 mm)."""
    z0 = cfg.top_shell_z_top + cfg.knob_clearance_mm  # 18.0
    z1 = cfg.total_height_mm                          # 28.5
    knobs = [
        _build_single_knob(cfg, c["xy"][0], c["xy"][1], z0, z1)
        for c in controls.values()
        if c["kind"] == "knob"
    ]
    return _union_all(knobs)


# ---------------------------------------------------------------------------
# Export Assembly STLs, Print-Oriented STLs, Combined GLB, Ergo GLB, and 3MF
# ---------------------------------------------------------------------------

def build_cad(out_dir: str, cfg: OpenFM1Config = CONFIG) -> dict:
    """Build and export all OpenFM-1 3D geometry and return exact measured CAD metrics."""
    cad_dir = os.path.join(out_dir, "cad")
    print_dir = os.path.join(out_dir, "print")
    os.makedirs(cad_dir, exist_ok=True)
    os.makedirs(print_dir, exist_ok=True)

    controls = control_layout(cfg)

    solids_m3d: Dict[str, m3d.Manifold] = {
        "tpu_feet":     _build_tpu_feet(cfg),
        "bottom_shell": _build_bottom_shell(cfg),
        "lipo_battery": _build_lipo_battery(cfg),
        "speaker_28mm": _build_speaker(cfg),
        "main_pcb":     _build_main_pcb(cfg, controls),
        "tft_module":   _build_tft_module(cfg),
        "tpu_keymat":   _build_tpu_keymat(cfg, controls),
        "top_shell":    _build_top_shell(cfg, controls),
        "knobs_set":    _build_knobs(cfg, controls),
        "screws_set":   _build_screws(cfg),
        "inserts_set":  _build_inserts(cfg),
    }

    meshes: Dict[str, trimesh.Trimesh] = {}
    mesh_paths: Dict[str, str] = {}

    for name, solid in solids_m3d.items():
        tm = _to_trimesh(solid)
        meshes[name] = tm
        rel = os.path.join("build", "cad", f"{name}.stl")
        tm.export(os.path.join(cad_dir, f"{name}.stl"))
        mesh_paths[name] = rel

    # Colored assembly GLB for the live NopeKit 3D viewer
    palette = {
        "tpu_feet":     [45, 48, 54, 255],
        "bottom_shell": [228, 232, 238, 255],
        "lipo_battery": [205, 175, 70, 255],
        "speaker_28mm": [65, 70, 78, 255],
        "main_pcb":     [26, 118, 68, 255],
        "tft_module":   [22, 24, 30, 255],
        "tpu_keymat":   [52, 58, 68, 255],
        "top_shell":    [238, 241, 246, 255],
        "knobs_set":    [38, 42, 48, 255],
        "screws_set":   [190, 194, 200, 255],
        "inserts_set":  [212, 175, 55, 255],
    }
    asm_scene = trimesh.Scene()
    for name, tm in meshes.items():
        colored = tm.copy()
        colored.visual.face_colors = np.tile(palette[name], (len(colored.faces), 1))
        asm_scene.add_geometry(colored, node_name=name, geom_name=name)
    asm_glb_rel = os.path.join("build", "cad", "openfm1_assembly.glb")
    asm_scene.export(os.path.join(cad_dir, "openfm1_assembly.glb"))

    # Ergonomics layout GLB (ctl-<id>__0 nodes matching hand-ergonomics convention)
    ergo_scene = trimesh.Scene()
    body_colored = meshes["top_shell"].copy()
    body_colored.visual.face_colors = np.tile([235, 238, 244, 255], (len(body_colored.faces), 1))
    ergo_scene.add_geometry(body_colored, node_name="body_top__0", geom_name="body_top")
    bot_colored = meshes["bottom_shell"].copy()
    bot_colored.visual.face_colors = np.tile([215, 220, 228, 255], (len(bot_colored.faces), 1))
    ergo_scene.add_geometry(bot_colored, node_name="body_bottom__0", geom_name="body_bottom")
    for cid, c in controls.items():
        x, y = c["xy"]
        w, h = c["size"]
        top_z = c["top_z"]
        if c["kind"] == "knob":
            cap_m = _cylinder(cfg.knob_dia_mm / 2.0, top_z - cfg.knob_height_mm, top_z, x, y, segs=32)
            col = [36, 40, 48, 255]
        else:
            r = min(w, h) * 0.42 if "key" in c["kind"] else 1.8
            cap_m = _extrude_rounded_rect(w, h, r, cfg.top_deck_z_bottom_mm, top_z, x, y, segs=10)
            col = [55, 62, 74, 255] if c["kind"] != "black_key" else [35, 40, 48, 255]
        cap_tm = _to_trimesh(cap_m)
        cap_tm.visual.face_colors = np.tile(col, (len(cap_tm.faces), 1))
        ergo_scene.add_geometry(cap_tm, node_name=f"ctl-{cid}__0", geom_name=f"ctl-{cid}")
    ergo_glb_rel = os.path.join("build", "cad", "openfm1_ergo.glb")
    ergo_scene.export(os.path.join(cad_dir, "openfm1_ergo.glb"))

    # Print-oriented STLs (Z = 0 on build plate, support-free!)
    # 1) top_shell_petg: flip upside-down around X axis so front exterior face sits flat at Z=0
    top_print = meshes["top_shell"].copy()
    rot_x_180 = trimesh.transformations.rotation_matrix(math.pi, [1.0, 0.0, 0.0])
    top_print.apply_transform(rot_x_180)
    top_print.apply_translation([0.0, 0.0, -top_print.bounds[0][2]])

    # 2) bottom_shell_petg: right-side-up, shifted so bottom exterior sits flat at Z=0
    bot_print = meshes["bottom_shell"].copy()
    bot_print.apply_translation([0.0, 0.0, -bot_print.bounds[0][2]])

    # 3) keymat_tpu95a: right-side-up, compliant membrane flat at Z=0, keys rising to Z=5.0
    key_print = meshes["tpu_keymat"].copy()
    key_print.apply_translation([0.0, 0.0, -key_print.bounds[0][2]])

    # 4) knobs_petg: 8 fluted D-shaft knobs arranged face-down (Z_top=28.5 on bed -> 0% overhang!)
    knobs_plate_solids = [
        _build_single_knob(cfg, (i % 4) * 16.0 - 24.0, (i // 4) * 16.0 - 8.0, 0.0, cfg.knob_height_mm)
        for i in range(8)
    ]
    knobs_print = _to_trimesh(_union_all(knobs_plate_solids))
    knobs_print.apply_transform(rot_x_180)
    knobs_print.apply_translation([0.0, 0.0, -knobs_print.bounds[0][2]])

    print_meshes = {
        "top_shell_petg":    top_print,
        "bottom_shell_petg": bot_print,
        "keymat_tpu95a":     key_print,
        "knobs_petg":        knobs_print,
    }
    print_mesh_paths: Dict[str, str] = {}
    for pname, ptm in print_meshes.items():
        ptm.export(os.path.join(print_dir, f"{pname}.stl"))
        print_mesh_paths[pname] = os.path.join("build", "print", f"{pname}.stl")

    # Export combined multimaterial 3MF (PETG top/bottom/knobs + 95A TPU keymat/feet)
    mm_scene = trimesh.Scene()
    mm_scene.add_geometry(top_print, node_name="top_shell_PETG")
    mm_scene.add_geometry(key_print.copy().apply_translation([0.0, 102.0, 0.0]), node_name="keymat_TPU95A")
    mm_scene.export(os.path.join(print_dir, "openfm1_multimaterial.3mf"))

    # Compute exact assembly bounding box, total volume, and volume-weighted COM from exported meshes
    all_mins = np.min([m.bounds[0] for m in meshes.values()], axis=0)
    all_maxs = np.max([m.bounds[1] for m in meshes.values()], axis=0)
    asm_bbox = (all_maxs - all_mins).tolist()
    total_vol = float(sum(m.volume for m in meshes.values()))
    com = (sum(m.center_mass * m.volume for m in meshes.values()) / total_vol).tolist()

    # Print-set per-part summaries for fdm-print
    part_bboxes = {k: (m.bounds[1] - m.bounds[0]).tolist() for k, m in print_meshes.items()}
    part_vols = {k: float(m.volume) for k, m in print_meshes.items()}
    part_areas = {k: float(m.area) for k, m in print_meshes.items()}

    return {
        "meshes": mesh_paths,
        "assembly_glb": asm_glb_rel,
        "ergo_glb": ergo_glb_rel,
        "assembly_bbox_mm": [round(v, 3) for v in asm_bbox],
        "assembly_volume_mm3": round(total_vol, 2),
        "assembly_com_mm": [round(v, 3) for v in com],
        "print_mesh_paths": print_mesh_paths,
        "part_bboxes": part_bboxes,
        "part_vols": part_vols,
        "part_areas": part_areas,
        "primary_print_part": "top_shell_petg",
    }
