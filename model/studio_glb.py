# SPDX-License-Identifier: Apache-2.0
"""Build the full-color PBR studio assembly GLB for OpenFM-1.

Combines:
  1. Real 6-layer ENIG PCB geometry exported from build/pcb/openfm1.kicad_pcb via
     `kicad-cli pcb export glb` (FR-4 substrate with 690 holes, soldermask with
     pad openings, routed F.Cu/B.Cu copper traces, ENIG gold pads & vias, and
     white F.SilkS/B.SilkS legends), consolidated by layer with anti-z-fighting
     normal offsets and baked product-frame coordinates.
  2. All 203 placed SMD/THT 3D components read directly from openfm1.kicad_pcb
     (exact coordinates, side, and rotation), grouped into realistic PBR buckets
     (QFN/SOIC/MSOP epoxy, stainless USB-C/crystal/encoder shafts, white/silicone
     tactile switches, glowing 0603 LEDs, dark 3.5 mm TRS audio jacks, cream JST
     headers, tan MLCC caps, dark resistors/diodes, ceramic BLE antenna).
  3. Named PBR materials on every printable/customizable part so the web viewer's
     Gripster-style color picker can swap finishes (including translucent shells
     and PCB soldermask colors) in real time without rebuilding geometry.
  4. Procedural 240x240 OpenFM-1 FM synthesizer UI texture on the 1.54" ST7789
     IPS TFT display screen.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import struct
import subprocess
from typing import Dict, List, Optional, Tuple

import manifold3d as m3d
import numpy as np
import trimesh
from PIL import Image, ImageDraw, ImageFont

from cad_builder import (
    _box,
    _build_bottom_shell,
    _build_inserts,
    _build_knobs,
    _build_lipo_battery,
    _build_screws,
    _build_top_shell,
    _build_tpu_feet,
    _cylinder,
    _d_shaft,
    _extrude_rounded_rect,
    _to_trimesh,
    _union_all,
)
from openfm1_spec import (
    CONFIG,
    SCREW_BOSSES_XY,
    SPEAKER_CENTER_XY,
    TFT_CENTER_XY,
    OpenFM1Config,
    control_layout,
)


# ---------------------------------------------------------------------------
# Color / PBR Material Helpers (glTF baseColorFactor is LINEAR RGBA)
# ---------------------------------------------------------------------------

def _srgb_channel_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _hex_to_linear_rgba(hex_rgb: str, alpha: float = 1.0) -> List[float]:
    h = hex_rgb.lstrip("#")
    r = _srgb_channel_to_linear(int(h[0:2], 16) / 255.0)
    g = _srgb_channel_to_linear(int(h[2:4], 16) / 255.0)
    b = _srgb_channel_to_linear(int(h[4:6], 16) / 255.0)
    return [round(r, 5), round(g, 5), round(b, 5), round(float(alpha), 4)]


def _pbr(
    name: str,
    hex_rgb: str,
    *,
    alpha: float = 1.0,
    metallic: float = 0.0,
    roughness: float = 0.45,
    double_sided: bool = False,
    emissive_hex: Optional[str] = None,
) -> trimesh.visual.material.PBRMaterial:
    kwargs: dict = dict(
        name=name,
        baseColorFactor=_hex_to_linear_rgba(hex_rgb, alpha),
        metallicFactor=float(metallic),
        roughnessFactor=float(roughness),
        doubleSided=bool(double_sided or alpha < 1.0),
    )
    if alpha < 1.0:
        kwargs["alphaMode"] = "BLEND"
    if emissive_hex:
        kwargs["emissiveFactor"] = _hex_to_linear_rgba(emissive_hex, 1.0)[:3]
    return trimesh.visual.material.PBRMaterial(**kwargs)


def _materials() -> Dict[str, trimesh.visual.material.PBRMaterial]:
    """Named PBR material library (matches site/custom/palette.js material names)."""
    return {
        # User-customizable printable & PCB finishes
        "shell_petg": _pbr("shell_petg", "#7a5aa6", alpha=0.58, roughness=0.32, double_sided=True),
        "keys_tpu": _pbr("keys_tpu", "#e6e8ec", roughness=0.68),
        "sharps_tpu": _pbr("sharps_tpu", "#282b32", roughness=0.68),
        "knobs_petg": _pbr("knobs_petg", "#2b2f38", roughness=0.38),
        "pcb_soldermask": _pbr("pcb_soldermask", "#0e5c2c", metallic=0.04, roughness=0.30, double_sided=True),
        "pcb_traces": _pbr("pcb_traces", "#1f8c4a", metallic=0.45, roughness=0.28, double_sided=True),

        # Non-picker hardware & PCB realism materials
        "feet_tpu": _pbr("feet_tpu", "#202329", roughness=0.85),
        "keymat_nub_pad": _pbr("keymat_nub_pad", "#2b2f38", roughness=0.78),
        "knob_marker": _pbr("knob_marker", "#f4f6fa", roughness=0.35),
        "pcb_substrate": _pbr("pcb_substrate", "#928154", roughness=0.68),
        "pcb_enig": _pbr("pcb_enig", "#e5be4d", metallic=0.90, roughness=0.22, double_sided=True),
        "pcb_silkscreen": _pbr("pcb_silkscreen", "#f4f5ef", roughness=0.50, double_sided=True),
        "pcb_ic_epoxy": _pbr("pcb_ic_epoxy", "#1b1e23", roughness=0.42),
        "pcb_metal": _pbr("pcb_metal", "#ccd2da", metallic=0.88, roughness=0.24),
        "pcb_switch_body": _pbr("pcb_switch_body", "#e5e2d9", roughness=0.52),
        "pcb_switch_dome": _pbr("pcb_switch_dome", "#4b505c", roughness=0.72),
        "pcb_led": _pbr("pcb_led", "#f5fbff", roughness=0.20, emissive_hex="#246c88"),
        "pcb_connector_dark": _pbr("pcb_connector_dark", "#24272f", roughness=0.48),
        "pcb_connector_white": _pbr("pcb_connector_white", "#eee9db", roughness=0.48),
        "pcb_mlcc": _pbr("pcb_mlcc", "#ba8b55", roughness=0.32),
        "pcb_resistor": _pbr("pcb_resistor", "#23262d", roughness=0.52),
        "pcb_ceramic": _pbr("pcb_ceramic", "#ece9df", roughness=0.34),
        "tft_bezel": _pbr("tft_bezel", "#13151a", roughness=0.14),
        "lipo_pouch": _pbr("lipo_pouch", "#d2b86a", metallic=0.58, roughness=0.30),
        "speaker_basket": _pbr("speaker_basket", "#383d46", metallic=0.72, roughness=0.36),
        "speaker_magnet": _pbr("speaker_magnet", "#c3cad4", metallic=0.88, roughness=0.22),
        "screw_steel": _pbr("screw_steel", "#c8ced6", metallic=0.90, roughness=0.22),
        "insert_brass": _pbr("insert_brass", "#deb648", metallic=0.88, roughness=0.25),
    }


def _apply_pbr(mesh: trimesh.Trimesh, mat: trimesh.visual.material.PBRMaterial) -> trimesh.Trimesh:
    m = mesh.copy()
    m.visual = trimesh.visual.TextureVisuals(material=mat)
    return m


# ---------------------------------------------------------------------------
# Procedural 240x240 OpenFM-1 TFT Display Texture + UV-Mapped Screen Quad
# ---------------------------------------------------------------------------

def _make_tft_screen_image(size: int = 384) -> Image.Image:
    """Draw a crisp OpenFM-1 4-OP FM synthesizer screen graphic."""
    img = Image.new("RGBA", (size, size), (12, 16, 24, 255))
    draw = ImageDraw.Draw(img)

    # Subtle status header bar
    draw.rectangle([0, 0, size, 48], fill=(22, 30, 44, 255))
    draw.line([(0, 48), (size, 48)], fill=(45, 212, 191, 255), width=2)

    try:
        font_lg = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", 26)
        font_md = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", 19)
        font_sm = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 15)
    except OSError:
        font_lg = ImageFont.load_default()
        font_md = font_lg
        font_sm = font_lg

    draw.text((16, 11), "OPENFM-1", fill=(240, 248, 255, 255), font=font_lg)
    draw.text((size - 104, 15), "ALG 04", fill=(45, 212, 191, 255), font=font_md)

    # Patch title & voice bar
    draw.text((16, 62), "012 ELECTRIC PIANO", fill=(255, 190, 92, 255), font=font_md)
    draw.text((16, 90), "4-OP FM  POLY 8  BPM 120", fill=(148, 166, 188, 255), font=font_sm)

    # Glowing FM waveform oscilloscope box
    bx0, by0, bx1, by1 = 16, 120, size - 16, 232
    draw.rounded_rectangle([bx0, by0, bx1, by1], radius=8, fill=(16, 24, 36, 255), outline=(42, 62, 86, 255), width=2)
    mid_y = (by0 + by1) // 2
    draw.line([(bx0 + 6, mid_y), (bx1 - 6, mid_y)], fill=(34, 48, 66, 255), width=1)
    pts = []
    for px in range(bx0 + 8, bx1 - 8, 2):
        t = (px - bx0) / float(bx1 - bx0)
        y = mid_y - int(36.0 * math.sin(2.0 * math.pi * 2.0 * t + 1.85 * math.sin(2.0 * math.pi * 6.0 * t)))
        pts.append((px, y))
    if len(pts) > 1:
        draw.line(pts, fill=(45, 224, 196, 255), width=3)

    # 4 Operator level meters at bottom
    op_colors = [
        (45, 212, 191, 255),
        (249, 115, 22, 255),
        (168, 85, 247, 255),
        (56, 189, 248, 255),
    ]
    op_levels = [0.88, 0.64, 0.78, 0.46]
    op_labels = ["OP1", "OP2", "OP3", "OP4"]
    bar_w = (size - 32 - 3 * 12) // 4
    y_bot = size - 36
    y_top = 250
    for i in range(4):
        x0 = 16 + i * (bar_w + 12)
        x1 = x0 + bar_w
        draw.rounded_rectangle([x0, y_top, x1, y_bot], radius=5, fill=(22, 30, 44, 255))
        fh = int((y_bot - y_top - 6) * op_levels[i])
        draw.rounded_rectangle([x0 + 3, y_bot - 3 - fh, x1 - 3, y_bot - 3], radius=3, fill=op_colors[i])
        draw.text((x0 + 18, y_bot + 8), op_labels[i], fill=(204, 216, 232, 255), font=font_sm)

    return img


def _build_tft_parts(cfg: OpenFM1Config, mats: Dict[str, trimesh.visual.material.PBRMaterial]) -> List[Tuple[str, trimesh.Trimesh]]:
    """Build glossy black TFT housing + UV-mapped glowing FM-1 display screen."""
    tx, ty = TFT_CENTER_XY
    tw, th, tz = cfg.tft_module_mm
    z_top = cfg.top_deck_z_bottom_mm  # 15.5
    z_bot = z_top - tz                # 12.7

    bezel = _apply_pbr(_to_trimesh(_box(tw, th, z_bot, z_top, tx, ty)), mats["tft_bezel"])

    # Active 27.7 x 27.7 mm IPS screen plane seated 0.08 mm proud of bezel top inside the window
    sw, sh = 27.6, 27.6
    sz = z_top + 0.08
    verts = np.array([
        [tx - sw / 2.0, ty - sh / 2.0, sz],
        [tx + sw / 2.0, ty - sh / 2.0, sz],
        [tx + sw / 2.0, ty + sh / 2.0, sz],
        [tx - sw / 2.0, ty + sh / 2.0, sz],
    ], dtype=np.float64)
    faces = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int64)
    # glTF UV origin is top-left (PIL top=0 -> v=1 in trimesh UV space)
    uv = np.array([
        [0.0, 0.0],
        [1.0, 0.0],
        [1.0, 1.0],
        [0.0, 1.0],
    ], dtype=np.float64)
    img = _make_tft_screen_image(384)
    scr_mat = trimesh.visual.material.PBRMaterial(
        name="tft_screen",
        baseColorTexture=img,
        emissiveTexture=img,
        emissiveFactor=[0.55, 0.55, 0.55],
        metallicFactor=0.0,
        roughnessFactor=0.18,
    )
    screen = trimesh.Trimesh(vertices=verts, faces=faces, process=False)
    screen.visual = trimesh.visual.TextureVisuals(uv=uv, material=scr_mat)
    return [
        ("tft_module__bezel", bezel),
        ("tft_module__screen", screen),
    ]


# ---------------------------------------------------------------------------
# Split TPU Keymat (White Keys + Function Buttons vs Black Sharp/Flat Keys)
# and Knurled Knobs with Top Position Indicators
# ---------------------------------------------------------------------------

def _build_tpu_keymat_parts(
    cfg: OpenFM1Config,
    controls: Dict[str, dict],
    mats: Dict[str, trimesh.visual.material.PBRMaterial],
) -> List[Tuple[str, trimesh.Trimesh]]:
    z_nub = 14.00
    z_web = 14.65
    z_mid = cfg.top_deck_z_bottom_mm                        # 15.50
    z_top = cfg.top_shell_z_top + cfg.key_protrusion_mm     # 19.50

    zones = [
        _extrude_rounded_rect(147.0, 38.0, 5.0, z_nub, z_mid, 0.0, -24.5, segs=10),
        _extrude_rounded_rect(68.0, 26.0, 4.0, z_nub, z_mid, 43.0, 10.0, segs=10),
        _extrude_rounded_rect(28.0, 12.0, 3.0, z_nub, z_mid, -55.25, 0.5, segs=8),
        _box(6.0, 12.0, z_nub, z_mid, 43.0, -5.0),
        _box(6.0, 12.0, z_nub, z_mid, -55.25, -5.0),
    ]

    dome_wells: List[m3d.Manifold] = []
    white_caps: List[m3d.Manifold] = []
    sharp_caps: List[m3d.Manifold] = []
    nub_tips: List[m3d.Manifold] = []

    for c in controls.values():
        if c["kind"] == "knob":
            continue
        x, y = c["xy"]
        w, h = c["size"]
        # Individual annular living-hinge dome pocket (Ø6.2 mm) + central Ø3.0 mm actuator stem
        well_outer = _cylinder(3.10, z_nub - 0.2, z_web, x, y, segs=24)
        nub_keep = _cylinder(1.50, z_nub + 0.14, z_web + 0.2, x, y, segs=20)
        dome_wells.append(well_outer - nub_keep)
        # Dark carbon-style actuator tip disk at bottom of each plunger (Z = 14.00 .. 14.16)
        nub_tips.append(_cylinder(1.48, z_nub, z_nub + 0.16, x, y, segs=20))
        r = min(w, h) * 0.42 if "key" in c["kind"] else 1.8
        cap = _extrude_rounded_rect(w, h, r, z_mid, z_top, x, y, segs=10)
        if c["kind"] == "black_key":
            sharp_caps.append(cap)
        else:
            white_caps.append(cap)

    boss_notches = [
        _cylinder(cfg.boss_r_mm + 0.5, z_nub - 0.5, z_mid + 0.5, bx, by, segs=24)
        for bx, by in SCREW_BOSSES_XY
    ]
    base_solid = _union_all(zones) - _union_all(dome_wells + boss_notches)
    white_solid = _union_all([base_solid] + white_caps)
    out = [
        ("tpu_keymat__keys", _apply_pbr(_to_trimesh(white_solid), mats["keys_tpu"])),
        ("tpu_keymat__nubs", _apply_pbr(_to_trimesh(_union_all(nub_tips)), mats["keymat_nub_pad"])),
    ]
    if sharp_caps:
        out.append(("tpu_keymat__sharps", _apply_pbr(_to_trimesh(_union_all(sharp_caps)), mats["sharps_tpu"])))
    return out


def _build_knob_parts(
    cfg: OpenFM1Config,
    controls: Dict[str, dict],
    mats: Dict[str, trimesh.visual.material.PBRMaterial],
) -> List[Tuple[str, trimesh.Trimesh]]:
    z1 = cfg.total_height_mm                          # 28.5
    r_knob = cfg.knob_dia_mm / 2.0
    bodies = _build_knobs(cfg, controls)
    markers: List[m3d.Manifold] = []
    for c in controls.values():
        if c["kind"] != "knob":
            continue
        x, y = c["xy"]
        # Crisp indicator line on top pointing toward 12 o'clock (+Y)
        markers.append(_box(1.1, r_knob * 0.68, z1 - 0.05, z1 + 0.12, x, y + r_knob * 0.30))
    return [
        ("knobs_set__bodies", _apply_pbr(_to_trimesh(bodies), mats["knobs_petg"])),
        ("knobs_set__markers", _apply_pbr(_to_trimesh(_union_all(markers)), mats["knob_marker"])),
    ]


def _build_speaker_parts(
    cfg: OpenFM1Config,
    mats: Dict[str, trimesh.visual.material.PBRMaterial],
) -> List[Tuple[str, trimesh.Trimesh]]:
    sx, sy = SPEAKER_CENTER_XY
    z0 = cfg.cavity_floor_z
    z1 = z0 + cfg.speaker_h_mm
    basket = _cylinder(cfg.speaker_dia_mm / 2.0, z0, z1 - 0.8, sx, sy, segs=48)
    magnet = _cylinder(cfg.speaker_dia_mm * 0.28, z1 - 0.8, z1, sx, sy, segs=36)
    return [
        ("speaker_28mm__basket", _apply_pbr(_to_trimesh(basket), mats["speaker_basket"])),
        ("speaker_28mm__magnet", _apply_pbr(_to_trimesh(magnet), mats["speaker_magnet"])),
    ]


# ---------------------------------------------------------------------------
# KiCad 9 Real PCB GLB Extraction (Fast Binary Parser + Layer Consolidation)
# ---------------------------------------------------------------------------

def _ensure_kicad_bare_glb(pcb_path: str, out_glb: str) -> str:
    """Export bare KiCad 9 PCB GLB (tracks, pads, vias, soldermask, silkscreen) when missing/stale."""
    if os.path.isfile(out_glb) and os.path.getmtime(out_glb) >= os.path.getmtime(pcb_path):
        return out_glb
    os.makedirs(os.path.dirname(out_glb), exist_ok=True)
    subprocess.run(
        [
            "kicad-cli", "pcb", "export", "glb", "--force",
            "--no-components",
            "--include-tracks", "--include-pads", "--include-zones",
            "--include-silkscreen", "--include-soldermask",
            "-o", out_glb, pcb_path,
        ],
        check=True,
        capture_output=True,
    )
    return out_glb


def _weld_mesh_fast(V: np.ndarray, N: np.ndarray, F: np.ndarray, decimals: int = 3) -> trimesh.Trimesh:
    """Weld duplicate vertices cleanly to shrink GLB size while keeping normals sharp."""
    # Round position + normal sign so flat top/bottom faces stay crisp
    key = np.hstack([np.round(V, decimals), np.round(N, 1)])
    _, uniq_idx, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    V2 = V[uniq_idx]
    N2 = N[uniq_idx]
    F2 = inv[F]
    return trimesh.Trimesh(vertices=V2, faces=F2, vertex_normals=N2, process=False)


def _extract_kicad_pcb_layers(
    pcb_glb_path: str,
    cfg: OpenFM1Config,
    mats: Dict[str, trimesh.visual.material.PBRMaterial],
) -> List[Tuple[str, trimesh.Trimesh]]:
    """Read KiCad 9 bare PCB GLB, transform into device coordinates, and apply realistic PBR materials."""
    with open(pcb_glb_path, "rb") as f:
        magic, ver, _length = struct.unpack("<4sII", f.read(12))
        if magic != b"glTF" or ver != 2:
            raise ValueError(f"Unexpected GLB header in {pcb_glb_path}")
        clen, _ctype = struct.unpack("<I4s", f.read(8))
        gltf = json.loads(f.read(clen))
        blen, _btype = struct.unpack("<I4s", f.read(8))
        bin_data = f.read(blen)

    bvs = gltf["bufferViews"]
    accs = gltf["accessors"]
    dmap = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
    cmap = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}

    def read_acc(idx: int) -> np.ndarray:
        a = accs[idx]
        bv = bvs[a["bufferView"]]
        off = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
        arr = np.frombuffer(bin_data, dtype=dmap[a["componentType"]], count=a["count"] * cmap[a["type"]], offset=off)
        return arr.reshape(-1, cmap[a["type"]]) if cmap[a["type"]] > 1 else arr

    # KiCad GLB (metres, Y-up, Z = KiCad Y-down) -> OpenFM-1 device frame (mm, Z-up, centered XY)
    z_base = cfg.pcb_standoff_z_mm + 0.045  # aligns 1.51 mm FR-4 core symmetrically inside 10.5..12.1 mm

    def to_dev_pos(V: np.ndarray) -> np.ndarray:
        out = np.empty_like(V)
        out[:, 0] = V[:, 0] - cfg.pcb_w_mm / 2.0
        out[:, 1] = cfg.pcb_h_mm / 2.0 - V[:, 2]
        out[:, 2] = z_base + V[:, 1]
        return out

    def to_dev_nrm(N: np.ndarray) -> np.ndarray:
        out = np.empty_like(N)
        out[:, 0] = N[:, 0]
        out[:, 1] = -N[:, 2]
        out[:, 2] = N[:, 1]
        return out

    # Merge meshes by logical PCB layer
    raw_layers: Dict[str, List[Tuple[np.ndarray, np.ndarray, np.ndarray]]] = {}
    for mesh in gltf.get("meshes", []):
        mname = mesh.get("name", "")
        if mname.endswith("_PCB"):
            bucket = "substrate"
        elif mname.endswith("_soldermask"):
            bucket = "soldermask"
        elif mname.endswith("_copper"):
            bucket = "copper"
        elif mname.endswith("_pad") or mname.endswith("_via"):
            bucket = "enig"
        elif mname.endswith("_silkscreen"):
            bucket = "silkscreen"
        else:
            continue

        vs, ns, fs = [], [], []
        voff = 0
        for p in mesh["primitives"]:
            pos = read_acc(p["attributes"]["POSITION"])
            nrm = read_acc(p["attributes"]["NORMAL"])
            idx = read_acc(p["indices"]).reshape(-1, 3)
            vs.append(pos)
            ns.append(nrm)
            fs.append(idx.astype(np.int64) + voff)
            voff += len(pos)
        V = np.vstack(vs).astype(np.float64) * 1000.0
        N = np.vstack(ns).astype(np.float64)
        F = np.vstack(fs)

        # Keep only outer top/bottom planar faces on copper/enig to avoid buried faces & cut file size by ~75%
        if bucket in ("copper", "enig"):
            fny = N[F, 1].mean(axis=1)
            fy = V[F, 1].mean(axis=1)
            keep = ((fy > 1.50) & (fny > 0.5)) | ((fy < 0.01) & (fny < -0.5))
            F = F[keep]
            if not len(F):
                continue
            used, inv = np.unique(F, return_inverse=True)
            V = V[used]
            N = N[used]
            F = inv.reshape(-1, 3)

        raw_layers.setdefault(bucket, []).append((V, N, F))

    # Explicit Z plane positioning (zero z-fighting, routed copper shimmers cleanly above soldermask,
    # ENIG gold pads/vias proud of tracks, white silkscreen proud on top!)
    # KiCad GLB natural top/bottom Y:
    #   substrate:   [0.000, 1.510] -> device Z [10.545, 12.055]
    #   soldermask:  [-0.050, 1.560] -> device Z [10.495, 12.105]
    #   copper:      [-0.035, 1.545] -> lift +0.032 along normal -> [10.478, 12.122]
    #   enig:        [-0.040, 1.550] -> lift +0.045 along normal -> [10.460, 12.140]
    #   silkscreen:  [-0.075, 1.585] -> lift +0.035 along normal -> [10.435, 12.165]
    layer_cfg = [
        ("substrate",  "main_pcb__substrate",  "pcb_substrate",  0.000, False),
        ("soldermask", "main_pcb__soldermask", "pcb_soldermask", 0.000, True),
        ("copper",     "main_pcb__copper",     "pcb_traces",     0.032, True),
        ("enig",       "main_pcb__enig",       "pcb_enig",       0.045, True),
        ("silkscreen", "main_pcb__silkscreen", "pcb_silkscreen", 0.035, True),
    ]

    result: List[Tuple[str, trimesh.Trimesh]] = []
    for bucket, node_name, mat_key, lift_mm, do_weld in layer_cfg:
        items = raw_layers.get(bucket)
        if not items:
            continue
        vs, ns, fs = [], [], []
        voff = 0
        for V, N, F in items:
            vs.append(V)
            ns.append(N)
            fs.append(F + voff)
            voff += len(V)
        V = to_dev_pos(np.vstack(vs))
        N = to_dev_nrm(np.vstack(ns))
        F = np.vstack(fs)
        if lift_mm != 0.0:
            V = V + N * lift_mm
        if do_weld:
            tm = _weld_mesh_fast(V, N, F, decimals=3)
        else:
            tm = trimesh.Trimesh(vertices=V, faces=F, vertex_normals=N, process=False)
        tm.visual = trimesh.visual.TextureVisuals(material=mats[mat_key])
        result.append((node_name, tm))

    return result


# ---------------------------------------------------------------------------
# All 203 Placed 3D Components Directly from build/pcb/openfm1.kicad_pcb
# ---------------------------------------------------------------------------

def _rot_box(
    w: float,
    h: float,
    z0: float,
    z1: float,
    cx: float,
    cy: float,
    deg: float = 0.0,
) -> m3d.Manifold:
    """Box centered at (cx, cy) spanning [z0, z1], rotated around Z by deg."""
    m = m3d.Manifold.cube([w, h, abs(z1 - z0)], center=True)
    if deg % 360.0 != 0.0:
        m = m.rotate([0.0, 0.0, deg])
    return m.translate([cx, cy, (z0 + z1) / 2.0])


def _extract_pcb_components(
    pcb_path: str,
    cfg: OpenFM1Config,
    mats: Dict[str, trimesh.visual.material.PBRMaterial],
) -> List[Tuple[str, trimesh.Trimesh]]:
    """Build crisp, realistically colored 3D component bodies for all 203 footprints on openfm1.kicad_pcb."""
    import pcbnew

    board = pcbnew.LoadBoard(pcb_path)
    z_top_surf = cfg.pcb_z_top + 0.02        # 12.12 mm
    z_bot_surf = cfg.pcb_standoff_z_mm - 0.02  # 10.48 mm
    shaft_top_z = cfg.top_shell_z_top + cfg.knob_clearance_mm + 5.0  # 23.0 mm (engages knob D-socket)

    buckets: Dict[str, List[m3d.Manifold]] = {}

    def add(mat_key: str, solid: m3d.Manifold) -> None:
        buckets.setdefault(mat_key, []).append(solid)

    def z_span(is_bottom: bool, height: float, offset: float = 0.0) -> Tuple[float, float]:
        if is_bottom:
            return (z_bot_surf - offset - height, z_bot_surf - offset)
        return (z_top_surf + offset, z_top_surf + offset + height)

    for fp in board.GetFootprints():
        fpid = str(fp.GetFPID().GetLibItemName())
        is_bot = bool(fp.IsFlipped())
        pos = fp.GetPosition()
        dx = pcbnew.ToMM(pos.x) - cfg.pcb_w_mm / 2.0
        dy = cfg.pcb_h_mm / 2.0 - pcbnew.ToMM(pos.y)
        deg = float(fp.GetOrientationDegrees())

        if "QFN-48" in fpid:
            z0, z1 = z_span(is_bot, 0.90)
            add("pcb_ic_epoxy", _rot_box(6.0, 6.0, z0, z1, dx, dy, deg))
            # Pin-1 dot marker
            add("pcb_silkscreen", _cylinder(0.35, z1 - 0.02, z1 + 0.06, dx - 2.1, dy + 2.1, segs=12))

        elif "SOIC-16" in fpid:
            z0, z1 = z_span(is_bot, 1.45)
            add("pcb_ic_epoxy", _rot_box(3.9, 9.9, z0, z1, dx, dy, deg))
            zl0, zl1 = z_span(is_bot, 0.35)
            add("pcb_metal", _rot_box(5.8, 9.4, zl0, zl1, dx, dy, deg))

        elif "SOIC-8" in fpid:
            z0, z1 = z_span(is_bot, 1.45)
            add("pcb_ic_epoxy", _rot_box(3.9, 4.9, z0, z1, dx, dy, deg))
            zl0, zl1 = z_span(is_bot, 0.35)
            add("pcb_metal", _rot_box(5.8, 4.5, zl0, zl1, dx, dy, deg))

        elif "MSOP-10" in fpid:
            z0, z1 = z_span(is_bot, 0.95)
            add("pcb_ic_epoxy", _rot_box(3.0, 3.0, z0, z1, dx, dy, deg))
            zl0, zl1 = z_span(is_bot, 0.25)
            add("pcb_metal", _rot_box(4.8, 2.7, zl0, zl1, dx, dy, deg))

        elif "SOT-23-5" in fpid:
            z0, z1 = z_span(is_bot, 1.10)
            add("pcb_ic_epoxy", _rot_box(1.6, 2.9, z0, z1, dx, dy, deg))

        elif "RotaryEncoder" in fpid:
            # Square metal body + Ø6.0 mm D-shaft rising 5 mm into knob D-socket
            z0, z1 = z_span(is_bot, 2.85)
            add("pcb_metal", _rot_box(11.4, 11.4, z0, z1, dx, dy, deg))
            add("pcb_connector_dark", _rot_box(10.0, 10.0, z0, z0 + 1.2, dx, dy, deg))
            add("pcb_metal", _d_shaft(cfg.shaft_dia_mm / 2.0, 1.60, z1, shaft_top_z, dx, dy, segs=28))

        elif "Potentiometer" in fpid:
            z0, z1 = z_span(is_bot, 2.85)
            add("pcb_connector_dark", _rot_box(9.6, 9.6, z0, z1, dx, dy, deg))
            add("pcb_metal", _d_shaft(cfg.shaft_dia_mm / 2.0, 1.60, z1, shaft_top_z, dx, dy, segs=28))

        elif "USB_C" in fpid:
            z0, z1 = z_span(is_bot, 3.16)
            add("pcb_metal", _rot_box(8.94, 7.35, z0, z1, dx, dy, deg))

        elif "Jack_3.5mm" in fpid:
            z0, z1 = z_span(is_bot, 3.60)
            add("pcb_connector_dark", _rot_box(6.0, 12.0, z0, z1, dx, dy, deg))
            # Metallic TRS barrel collar toward top edge (+Y)
            add("pcb_metal", _rot_box(5.2, 2.2, z0 + 0.3, z1 - 0.3, dx, dy + 6.2, 0.0))

        elif "SW_SPDT" in fpid:
            z0, z1 = z_span(is_bot, 1.80)
            add("pcb_metal", _rot_box(6.7, 2.6, z0, z1, dx, dy, deg))
            add("pcb_connector_dark", _rot_box(1.5, 2.0, z0 + 0.3, z1 - 0.2, dx, dy + 1.8, 0.0))

        elif "SW_SPST" in fpid:
            # Soft-touch tactile switch: white housing + dark silicone dome touching TPU nub (Z=14.0)
            z0, z1 = z_span(is_bot, 1.45)
            add("pcb_switch_body", _rot_box(4.7, 3.5, z0, z1, dx, dy, deg))
            add("pcb_switch_dome", _cylinder(1.25, z1, 14.00, dx, dy, segs=16))

        elif "LED_0603" in fpid:
            z0, z1 = z_span(is_bot, 0.70)
            add("pcb_led", _rot_box(1.6, 0.85, z0, z1, dx, dy, deg))

        elif "Hirose_FH12" in fpid:
            z0, z1 = z_span(is_bot, 2.00)
            add("pcb_connector_white", _rot_box(9.5, 4.8, z0, z1, dx, dy, deg))
            add("pcb_connector_dark", _rot_box(8.8, 1.4, z1 - 0.5, z1 + 0.2, dx, dy - 1.4, deg))

        elif "JST_PH" in fpid:
            w = 7.9 if "B3B" in fpid else 5.9
            z0, z1 = z_span(is_bot, 4.20)
            add("pcb_connector_white", _rot_box(w, 4.5, z0, z1, dx, dy, deg))

        elif "Crystal_SMD" in fpid:
            z0, z1 = z_span(is_bot, 0.75)
            add("pcb_metal", _rot_box(3.2, 2.5, z0, z1, dx, dy, deg))

        elif "Johanson" in fpid:
            z0, z1 = z_span(is_bot, 1.25)
            add("pcb_ceramic", _rot_box(3.2, 1.6, z0, z1, dx, dy, deg))

        elif "Fuse_1206" in fpid:
            z0, z1 = z_span(is_bot, 0.85)
            add("pcb_ceramic", _rot_box(3.2, 1.6, z0, z1, dx, dy, deg))

        elif "C_0603" in fpid or "L_0805" in fpid:
            w, h, t = (2.0, 1.25, 0.90) if "0805" in fpid else (1.6, 0.85, 0.75)
            z0, z1 = z_span(is_bot, t)
            add("pcb_mlcc", _rot_box(w, h, z0, z1, dx, dy, deg))

        elif "R_0603" in fpid or "D_SOD-323" in fpid:
            w, h, t = (1.7, 1.25, 0.85) if "SOD-323" in fpid else (1.6, 0.80, 0.50)
            z0, z1 = z_span(is_bot, t)
            add("pcb_resistor", _rot_box(w, h, z0, z1, dx, dy, deg))

    result: List[Tuple[str, trimesh.Trimesh]] = []
    for mat_key in sorted(buckets):
        tm = _to_trimesh(_union_all(buckets[mat_key]))
        tm.visual = trimesh.visual.TextureVisuals(material=mats[mat_key])
        result.append((f"main_pcb__comp_{mat_key}", tm))
    return result


# ---------------------------------------------------------------------------
# Full Studio Assembly Builder + Clean Vertical Explode Manifest
# ---------------------------------------------------------------------------

def _build_knurled_inserts(cfg: OpenFM1Config) -> m3d.Manifold:
    """Visual knurled brass M2x4.0 heat-set inserts with twin knurl bands & pilot taper."""
    z0 = cfg.lid_boss_z0_mm
    z1 = z0 + cfg.insert_len_mm
    r_core = cfg.insert_bore_r_mm - 0.04
    r_knurl = cfg.insert_od_mm / 2.0
    r_in = cfg.screw_d_mm / 2.0 + 0.02
    inserts: List[m3d.Manifold] = []
    for bx, by in SCREW_BOSSES_XY:
        core = _cylinder(r_core, z0, z1, bx, by, segs=24)
        # Twin stepped knurl bands (real Ruthex/CNC Kitchen M2x4 silhouette)
        band1 = _cylinder(r_knurl, z0 + 0.4, z0 + 1.6, bx, by, segs=18)
        band2 = _cylinder(r_knurl, z0 + 2.2, z0 + 3.4, bx, by, segs=18)
        bore = _cylinder(r_in, z0 - 0.2, z1 + 0.2, bx, by, segs=20)
        inserts.append(_union_all([core, band1, band2]) - bore)
    return _union_all(inserts)


def studio_explode_manifest(node_names: List[str]) -> dict:
    """Clean vertical Z-stack teardown offsets (Gripster-style, zero lateral drift)."""
    # Bottom-to-top assembly order, anchored on the populated 6-layer main PCB (Z=0)
    z_offsets = {
        "screws_set":   (0,  [0.0, 0.0, -76.0]),
        "tpu_feet":     (1,  [0.0, 0.0, -56.0]),
        "bottom_shell": (2,  [0.0, 0.0, -38.0]),
        "lipo_battery": (3,  [0.0, 0.0, -18.0]),
        "speaker_28mm": (4,  [0.0, 0.0, -18.0]),
        "main_pcb":     (5,  [0.0, 0.0,   0.0]),
        "tft_module":   (6,  [0.0, 0.0,  22.0]),
        "tpu_keymat":   (7,  [0.0, 0.0,  42.0]),
        "inserts_set":  (8,  [0.0, 0.0,  55.0]),
        "top_shell":    (9,  [0.0, 0.0,  68.0]),
        "knobs_set":    (10, [0.0, 0.0,  90.0]),
    }
    groups: Dict[str, List[str]] = {}
    for n in sorted(node_names):
        mover = n.split("__", 1)[0] if "__" in n else n
        groups.setdefault(mover, []).append(n)

    movers: Dict[str, dict] = {}
    for mover, nodes in sorted(groups.items(), key=lambda kv: z_offsets.get(kv[0], (99, [0, 0, 0]))[0]):
        rank, off = z_offsets.get(mover, (99, [0.0, 0.0, 0.0]))
        movers[mover] = {
            "offset": off,
            "nodes": nodes,
            "rank": rank,
        }
    return {
        "axes": {"thick": 2, "height": 1, "width": 0},
        "center": [0.0, 0.0, 14.25],
        "extent": [161.5, 96.5, 28.5],
        "step": 20.0,
        "movers": movers,
    }


def _inputs_digest(pcb_path: str) -> str:
    h = hashlib.sha256()
    here = os.path.dirname(os.path.abspath(__file__))
    for p in (
        pcb_path,
        os.path.abspath(__file__),
        os.path.join(here, "openfm1_spec.py"),
        os.path.join(here, "cad_builder.py"),
    ):
        if os.path.isfile(p):
            with open(p, "rb") as fh:
                h.update(fh.read())
    return h.hexdigest()[:16]


def build_studio_glb(root_dir: str, cfg: OpenFM1Config = CONFIG, force: bool = False) -> Tuple[str, dict]:
    """Generate build/cad/openfm1_studio.glb and return (glb_path, metadata_dict)."""
    pcb_path = os.path.join(root_dir, "build", "pcb", "openfm1.kicad_pcb")
    bare_glb = os.path.join(root_dir, "build", "pcb", "openfm1_kicad_bare.glb")
    out_glb = os.path.join(root_dir, "build", "cad", "openfm1_studio.glb")
    meta_path = os.path.join(root_dir, "build", "cad", "openfm1_studio.meta.json")

    digest = _inputs_digest(pcb_path)
    if not force and os.path.isfile(out_glb) and os.path.isfile(meta_path):
        try:
            with open(meta_path, "r", encoding="utf-8") as fh:
                cached = json.load(fh)
            if cached.get("digest") == digest:
                return out_glb, cached
        except (OSError, ValueError):
            pass

    mats = _materials()
    controls = control_layout(cfg)
    scene = trimesh.Scene()
    nodes: List[str] = []

    def add_node(name: str, tm: trimesh.Trimesh) -> None:
        scene.add_geometry(tm, node_name=name, geom_name=name)
        nodes.append(name)

    # 1. Printable & hardware enclosure parts with named PBR materials
    add_node("screws_set__0", _apply_pbr(_to_trimesh(_build_screws(cfg)), mats["screw_steel"]))
    add_node("tpu_feet__0", _apply_pbr(_to_trimesh(_build_tpu_feet(cfg)), mats["feet_tpu"]))
    add_node("bottom_shell__0", _apply_pbr(_to_trimesh(_build_bottom_shell(cfg)), mats["shell_petg"]))
    add_node("lipo_battery__0", _apply_pbr(_to_trimesh(_build_lipo_battery(cfg)), mats["lipo_pouch"]))
    for name, tm in _build_speaker_parts(cfg, mats):
        add_node(name, tm)
    for name, tm in _build_tft_parts(cfg, mats):
        add_node(name, tm)
    for name, tm in _build_tpu_keymat_parts(cfg, controls, mats):
        add_node(name, tm)
    add_node("inserts_set__0", _apply_pbr(_to_trimesh(_build_knurled_inserts(cfg)), mats["insert_brass"]))
    add_node("top_shell__0", _apply_pbr(_to_trimesh(_build_top_shell(cfg, controls)), mats["shell_petg"]))
    for name, tm in _build_knob_parts(cfg, controls, mats):
        add_node(name, tm)

    # 2. Realistic KiCad 9 6-layer ENIG PCB + 203 placed 3D components
    if os.path.isfile(pcb_path):
        _ensure_kicad_bare_glb(pcb_path, bare_glb)
        for name, tm in _extract_kicad_pcb_layers(bare_glb, cfg, mats):
            add_node(name, tm)
        for name, tm in _extract_pcb_components(pcb_path, cfg, mats):
            add_node(name, tm)

    os.makedirs(os.path.dirname(out_glb), exist_ok=True)
    scene.export(out_glb)

    explode = studio_explode_manifest(nodes)
    parts_map = {mv: rec["nodes"] for mv, rec in explode["movers"].items()}
    meta = {
        "digest": digest,
        "nodes": sorted(nodes),
        "parts": parts_map,
        "explode": explode,
        "units": "mm",
        "frame": "model frame, untransformed, Z-up, centered XY",
        "bytes": os.path.getsize(out_glb),
    }
    with open(meta_path, "w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=2)
    return out_glb, meta


if __name__ == "__main__":
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    glb, meta = build_studio_glb(root, force=True)
    print(f"Built {glb}: {meta['bytes'] / 1e6:.2f} MB, {len(meta['nodes'])} nodes, {len(meta['parts'])} movers")
    for mv, ns in meta["parts"].items():
        print(f"  {mv:14s}: {len(ns):2d} nodes -> {ns[:4]}{'...' if len(ns) > 4 else ''}")
