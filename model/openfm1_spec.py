# SPDX-License-Identifier: Apache-2.0
"""Single source of truth for the OpenFM-1 open-source M-VAVE FM-1 recreation.

All mechanical dimensions, control positions, stack-up heights, PCB coordinates,
and FM-1 binary-compatible GPIO/matrix tables live here. Every downstream
generator (3D CAD, print plates, KiCad 9 schematic & PCB, BOM, ergonomic layout,
thermal budget) derives its values from this module — nothing is typed twice.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Tuple


@dataclass
class OpenFM1Config:
    """Parametric configuration for OpenFM-1 (all linear units in mm)."""

    # Outer pocket envelope — matched to stock M-VAVE FM-1 (161.5 x 96.5 x 28.6 mm)
    # so existing MakerWorld FM-1 stands, travel covers, and knob caps fit.
    outer_w_mm: float = 161.5
    outer_h_mm: float = 96.5
    corner_r_mm: float = 10.0

    # Vertical stack-up (Z = 0.0 at bottom of TPU anti-slip feet)
    foot_height_mm: float = 1.0          # 1.0 mm thick 95A TPU anti-slip feet (>= 0.8 mm wall min)
    foot_recess_mm: float = 0.0          # flush bonded / press-fit pads on bottom exterior
    petg_wall_mm: float = 2.0            # rigid PETG outer wall & top/bottom deck (>= 4 perimeters at 0.42 mm)
    pcb_standoff_z_mm: float = 10.5      # bottom surface of main PCB
    pcb_thickness_mm: float = 1.6        # 4-layer FR4 JLCPCB standard
    switch_height_mm: float = 2.4        # soft-touch SMD silicone dome resting height to TPU membrane
    tpu_membrane_mm: float = 1.0         # 95A TPU compliant living-hinge membrane (>= 0.8 mm, 5 layers at 0.2 mm)
    top_deck_z_bottom_mm: float = 15.5   # underside of top PETG face (clamps TPU flange at Z=15.5)
    key_protrusion_mm: float = 2.0       # TPU key/button top proud of top shell exterior (Z=19.5)
    knob_clearance_mm: float = 0.5       # gap between top shell face and knob skirt
    knob_height_mm: float = 10.5         # knurled knob cap height -> top at Z=28.5 mm (<= 28.6 stock)
    knob_dia_mm: float = 12.0            # MakerWorld-compatible standard pocket synth knob OD
    shaft_dia_mm: float = 6.0            # EC11 / RK09K 6 mm shaft

    # Clearances & FDM 0.4 mm nozzle parameters
    key_radial_clearance_mm: float = 0.45  # lateral clearance between 95A TPU keys and PETG bezel cutouts
    pcb_edge_clearance_mm: float = 2.0     # wall_mm (2.0) + internal clearance (2.0) -> PCB 153.5 x 88.5 mm
    lipo_dim_mm: Tuple[float, float, float] = (60.0, 40.0, 6.2)  # DTP704060 2000 mAh 3.7 V 3-pin LiPo (1.3 mm swelling gap)
    speaker_dia_mm: float = 28.0
    speaker_h_mm: float = 4.5
    tft_module_mm: Tuple[float, float, float] = (34.0, 34.0, 2.8)  # 1.54" 240x240 ST7789 IPS module
    tft_window_mm: Tuple[float, float] = (29.0, 29.0)

    # FDM print settings (0.4 mm nozzle, PETG + 95A TPU)
    nozzle_d_mm: float = 0.40
    extrusion_width_mm: float = 0.42
    layer_height_mm: float = 0.20
    perimeters: int = 3
    bed_mm: Tuple[float, float, float] = (220.0, 220.0, 250.0)
    brim_mm: float = 5.0

    # Small-batch sourcing budget
    build_quantity: int = 5
    budget_per_unit_usd: float = 100.0

    @property
    def bottom_shell_z_min(self) -> float:
        return self.foot_height_mm

    @property
    def cavity_floor_z(self) -> float:
        return self.bottom_shell_z_min + self.petg_wall_mm

    @property
    def pcb_z_top(self) -> float:
        return self.pcb_standoff_z_mm + self.pcb_thickness_mm

    @property
    def top_shell_z_top(self) -> float:
        return self.top_deck_z_bottom_mm + self.petg_wall_mm

    @property
    def total_height_mm(self) -> float:
        return self.top_shell_z_top + self.knob_clearance_mm + self.knob_height_mm

    @property
    def pcb_w_mm(self) -> float:
        return self.outer_w_mm - 2.0 * (self.petg_wall_mm + self.pcb_edge_clearance_mm)

    @property
    def pcb_h_mm(self) -> float:
        return self.outer_h_mm - 2.0 * (self.petg_wall_mm + self.pcb_edge_clearance_mm)

    # Back-in M2 ISO 7380 button-head fasteners + M2 brass heat-set inserts (Gripster pattern:
    # zero front-face screws, recessed bottom wells with 44-deg zero-overhang ceiling, hollow
    # bottom standoffs, PCB clearance holes, top-shell downstand bosses with M2 brass inserts)
    screw_d_mm: float = 2.0
    screw_l_mm: float = 14.0
    screw_head_d_mm: float = 3.8
    screw_head_h_mm: float = 1.3
    screw_hole_r_mm: float = 1.2        # Ø2.4 mm M2 ISO 273 medium clearance bore
    back_well_r_mm: float = 2.1         # Ø4.2 mm recessed head pocket in bottom shell
    boss_r_mm: float = 2.6              # Ø5.2 mm PETG boss OD (bottom standoff & top downstand)
    insert_od_mm: float = 3.2           # M2x4.0 knurled brass heat-set insert OD
    insert_len_mm: float = 4.0          # M2x4.0 brass heat-set insert length
    insert_bore_r_mm: float = 1.4       # Ø2.8 mm melt-in pilot bore (OD - 0.4 mm)
    screw_bearing_z_mm: float = 2.30    # bearing plane of M2 button head (<= cavity_floor_z 3.0)

    @property
    def lid_boss_z0_mm(self) -> float:
        return self.pcb_z_top + 0.1     # 12.2 mm (0.1 mm clear of PCB top face)

    @property
    def lid_bore_top_mm(self) -> float:
        return self.top_shell_z_top - 0.95  # 16.55 mm (0.95 mm solid PETG roof under front face)

    @property
    def lipo_swelling_gap_mm(self) -> float:
        return self.pcb_standoff_z_mm - (self.cavity_floor_z + self.lipo_dim_mm[2])


CONFIG = OpenFM1Config()

# ---------------------------------------------------------------------------
# Exact FM-1 Binary-Compatible Matrix & Encoder Tables
# Source: inputs/specs/fm1_input.h (felucca-bsp boards/fm1/fm1_input.h)
# ---------------------------------------------------------------------------
# Row index -> AC7911BA GPIO port pin
FM1_MATRIX_ROWS: List[str] = ["PA0", "PA5", "PA6", "PA7", "PA8", "PB7"]

# LED line index (for matrix rows 1..4 -> PA5..PA8) -> AC7911BA GPIO port pin
FM1_LED_LINES: Dict[int, str] = {
    1: "PA9",   # lights LEDs on PA5 row
    2: "PA10",  # lights LEDs on PA6 row
    3: "PH6",   # lights LEDs on PA7 row
    4: "PH9",   # lights LEDs on PA8 row
}

# FM1_KEYMAP[row_idx][col_idx]: 0..13 = buttons, 14..40 = note keys (14=F3 .. 40=G5)
FM1_KEYMAP: List[List[int]] = [
    [-1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1],  # row 0: PA0 (encoders)
    [ 5, 11,  4, 10,  3,  9,  2,  8, -1, -1, -1],  # row 1: PA5 (buttons)
    [34, 35, 36, 37, 38, 40, 39, 13,  7,  6, 12],  # row 2: PA6 (upper notes + buttons)
    [23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33],  # row 3: PA7 (notes)
    [ 0,  1, 15, 14, 17, 16, 19, 18, 20, 21, 22],  # row 4: PA8 (OCT-/+ & lower notes)
    [-1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1],  # row 5: PB7 (encoder 6)
]

# FM1_ENC[enc_idx] = (colA, rowA, colB, rowB)
FM1_ENC: List[Tuple[int, int, int, int]] = [
    (0, 0, 1, 0),  # ENC0: KNOB4
    (2, 0, 3, 0),  # ENC1: KNOB3
    (8, 1, 9, 1),  # ENC2: KNOB2
    (8, 0, 9, 0),  # ENC3: KNOB1
    (6, 0, 7, 0),  # ENC4: ALGORITHM
    (4, 0, 5, 0),  # ENC5: SELECT
    (0, 5, 1, 5),  # ENC6: PRESETS
]

# Button ID (0..13) -> human label matching stock FM-1 panel silkscreen
FM1_BUTTON_LABELS: Dict[int, str] = {
    0: "OCT-",
    1: "OCT+",
    2: "FX",
    3: "SCL",
    4: "ENV",
    5: "LFO",
    6: "EDIT",
    7: "GLO",
    8: "HOME",
    9: "SAVE",
    10: "ARP",
    11: "SEQ",
    12: "PLAY",
    13: "REC",
}

FM1_NOTE_NAMES: List[str] = [
    "F3", "Fs3", "G3", "Gs3", "A3", "As3", "B3",
    "C4", "Cs4", "D4", "Ds4", "E4", "F4", "Fs4",
    "G4", "Gs4", "A4", "As4", "B4", "C5", "Cs5",
    "D5", "Ds5", "E5", "F5", "Fs5", "G5",
]

# Exact AC7911BA QFN-48 functional pin map (grounded in inputs/references/Pinout.md & felucca-bsp)
AC7911BA_PINMAP: Dict[int, Tuple[str, str]] = {
    # pin_number: (pin_name, net_name)
    1:  ("PA0",     "ROW_PA0"),
    2:  ("PA1",     "SR_RCLK"),
    3:  ("PA2",     "LCD_BL_OE"),      # Active-low LCD backlight AND 74HC595 /OE (critical FM-1 parity!)
    4:  ("PA3",     "SR_SRCLK"),
    5:  ("PA4",     "SR_SER"),
    6:  ("PA5",     "ROW_PA5"),
    7:  ("PA6",     "ROW_PA6"),
    8:  ("PA7",     "ROW_PA7"),
    9:  ("PA8",     "ROW_PA8"),
    10: ("PA9",     "LED_PA9"),
    11: ("PA10",    "LED_PA10"),
    12: ("VDDIO",   "3V3"),
    13: ("DACL",    "AUX_DACL"),
    14: ("AVSS",    "GND"),
    15: ("PB1",     "ADC_BATT"),       # Battery divider ADC ch3 (never drive low!)
    16: ("PB5",     "HP_DETECT"),      # Active-low headphone switch
    17: ("PB6",     "ADC_MASTER"),     # MASTER potentiometer ADC ch4
    18: ("PB7",     "ROW_PB7"),
    19: ("USB_DP",  "USB_DP"),
    20: ("USB_DM",  "USB_DM"),
    21: ("OSCI",    "XTAL_IN"),
    22: ("OSCO",    "XTAL_OUT"),
    23: ("RF_VDD",  "3V3"),
    24: ("WFRF",    "RF_ANT"),         # 2.4 GHz WiFi/BLE antenna feed
    25: ("RF_GND",  "GND"),
    26: ("PH6",     "LED_PH6"),
    27: ("PH8",     "MIDI_RX"),        # Optocoupled TRS MIDI-In -> UART1 RX (31250 baud)
    28: ("PH9",     "LED_PH9"),
    29: ("PC10",    "LCD_MOSI"),       # SPI1 MOSI
    30: ("PC9",     "LCD_SCK"),        # SPI1 CLK
    31: ("PC8",     "LCD_DC"),         # LCD D/C
    32: ("PC7",     "LCD_CS"),         # LCD CS (active low)
    33: ("PC6",     "I2S_SDIN"),       # ALNK0 I2S data out -> CS4344 SDIN
    34: ("PC2",     "I2S_LRCK"),       # ALNK0 LRCK -> CS4344 LRCK
    35: ("PC1",     "I2S_BCLK"),       # ALNK0 BCLK -> CS4344 SCLK
    36: ("PC0",     "I2S_MCLK"),       # ALNK0 MCLK -> CS4344 MCLK
    37: ("PC3",     "I2S_CLK_AUX"),    # ALNK0 RX clock reference
    38: ("PD0",     "SIP_FL_CS"),      # Internal SiP 1 MiB SPI NOR flash
    39: ("PD6",     "SIP_FL_PWR"),
    40: ("PD1",     "SIP_FL_DI"),
    41: ("PD4",     "SIP_FL_CLK"),
    42: ("PD5",     "SIP_FL_DO"),
    43: ("DCDC_SW", "SW_1V4"),         # 10 uH internal DC-DC inductor L2
    44: ("VBAT",    "VBAT_SW"),        # Switched battery supply
    45: ("SYSVDD",  "CAP_SYSVDD"),     # Core decoupling
    46: ("VDC14",   "CAP_VDC14"),      # 1.4 V domain decoupling
    47: ("VDD_LDO", "3V3"),
    48: ("VSS",     "GND"),
    49: ("EP",      "GND"),            # Exposed thermal/ground pad
}


def keymap_lookup() -> Dict[int, Tuple[int, int]]:
    """Return {key_id (0..40): (col_idx, row_idx)} from FM1_KEYMAP."""
    out: Dict[int, Tuple[int, int]] = {}
    for r, row in enumerate(FM1_KEYMAP):
        for c, kid in enumerate(row):
            if kid >= 0:
                out[kid] = (c, r)
    return out


def device_to_pcb_xy(x: float, y: float, cfg: OpenFM1Config = CONFIG) -> Tuple[float, float]:
    """Convert device frame (origin center, +X right, +Y up) to KiCad PCB frame (origin top-left, +X right, +Y down)."""
    return (round(x + cfg.pcb_w_mm / 2.0, 3), round(cfg.pcb_h_mm / 2.0 - y, 3))


def control_layout(cfg: OpenFM1Config = CONFIG) -> Dict[str, dict]:
    """Return exact device-frame positions and cap dimensions for every front-panel control.

    Derived from the 161.5 x 96.5 mm stock FM-1 envelope and inputs/references/front.jpg.
    """
    controls: Dict[str, dict] = {}

    # 1. Left 2x2 knob cluster + 4 top-right parameter knobs
    knobs = [
        ("pot_master",    "MASTER",    -65.0,  33.0, "pot"),
        ("enc_select",    "SELECT",    -46.0,  33.0, "enc5"),
        ("enc_presets",   "PRESETS",   -65.0,  15.0, "enc6"),
        ("enc_algorithm", "ALGORITHM", -46.0,  15.0, "enc4"),
        ("enc_knob1",     "KNOB1",      16.0,  33.0, "enc3"),
        ("enc_knob2",     "KNOB2",      33.3,  33.0, "enc2"),
        ("enc_knob3",     "KNOB3",      50.6,  33.0, "enc1"),
        ("enc_knob4",     "KNOB4",      67.9,  33.0, "enc0"),
    ]
    for cid, label, x, y, role in knobs:
        controls[cid] = {
            "id": cid,
            "label": label,
            "kind": "knob",
            "role": role,
            "xy": (x, y),
            "size": (cfg.knob_dia_mm, cfg.knob_dia_mm),
            "top_z": cfg.total_height_mm,
            "normal": (0.0, 0.0, 1.0),
            "grip": "left" if x < 0 else "right",
        }

    # 2. OCT- and OCT+ buttons (ids 0, 1)
    oct_btns = [
        ("btn_oct_dn", "OCT-", 0, -61.5, 0.5),
        ("btn_oct_up", "OCT+", 1, -49.0, 0.5),
    ]
    for cid, label, bid, x, y in oct_btns:
        controls[cid] = {
            "id": cid,
            "label": label,
            "kind": "button",
            "key_id": bid,
            "xy": (x, y),
            "size": (10.5, 6.4),
            "top_z": cfg.top_shell_z_top + cfg.key_protrusion_mm,
            "normal": (0.0, 0.0, 1.0),
            "grip": "left",
        }

    # 3. Right 2x6 function button grid (ids 2..13)
    grid_rows = [
        (15.0, [(2, "FX"), (3, "SCL"), (4, "ENV"), (5, "LFO"), (6, "EDIT"), (7, "GLO")]),
        ( 4.5, [(8, "HOME"), (9, "SAVE"), (10, "ARP"), (11, "SEQ"), (12, "PLAY"), (13, "REC")]),
    ]
    for y, row_items in grid_rows:
        for col_i, (bid, label) in enumerate(row_items):
            x = round(16.0 + col_i * 10.8, 3)
            cid = f"btn_{label.lower()}"
            controls[cid] = {
                "id": cid,
                "label": label,
                "kind": "button",
                "key_id": bid,
                "xy": (x, y),
                "size": (8.6, 7.6),
                "top_z": cfg.top_shell_z_top + cfg.key_protrusion_mm,
                "normal": (0.0, 0.0, 1.0),
                "grip": "right",
            }

    # 4. Bottom 27-key chromatic keybed (F3..G5 -> key_ids 14..40)
    # 16 lower "white" stadium-pill keys at 8.8 mm pitch, 11 upper "black" keys in 3-2-3-2-1 groups
    white_pitch = 8.8
    white_x0 = -7.5 * white_pitch  # -66.0 mm .. +66.0 mm
    white_notes = [0, 2, 4, 6, 7, 9, 11, 12, 14, 16, 18, 19, 21, 23, 24, 26]
    black_spec = [
        (1, 0.5), (3, 1.5), (5, 2.5),
        (8, 4.5), (10, 5.5),
        (13, 7.5), (15, 8.5), (17, 9.5),
        (20, 11.5), (22, 12.5),
        (25, 14.5),
    ]
    for idx, note_i in enumerate(white_notes):
        x = round(white_x0 + idx * white_pitch, 3)
        name = FM1_NOTE_NAMES[note_i]
        cid = f"key_{name.lower()}"
        controls[cid] = {
            "id": cid,
            "label": name,
            "kind": "white_key",
            "key_id": 14 + note_i,
            "xy": (x, -32.0),
            "size": (6.6, 14.0),
            "top_z": cfg.top_shell_z_top + cfg.key_protrusion_mm,
            "normal": (0.0, 0.0, 1.0),
            "grip": "left" if x < 0 else "right",
        }
    for note_i, slot in black_spec:
        x = round(white_x0 + slot * white_pitch, 3)
        name = FM1_NOTE_NAMES[note_i]
        cid = f"key_{name.lower()}"
        controls[cid] = {
            "id": cid,
            "label": name,
            "kind": "black_key",
            "key_id": 14 + note_i,
            "xy": (x, -15.5),
            "size": (6.6, 11.5),
            "top_z": cfg.top_shell_z_top + cfg.key_protrusion_mm,
            "normal": (0.0, 0.0, 1.0),
            "grip": "left" if x < 0 else "right",
        }

    return controls


# Display, battery, speaker, and top-edge I/O centers in device frame
TFT_CENTER_XY: Tuple[float, float] = (-15.5, 20.0)
LIPO_CENTER_XY: Tuple[float, float] = (18.0, -8.0)
SPEAKER_CENTER_XY: Tuple[float, float] = (-46.0, -14.0)

TOP_EDGE_IO: Dict[str, Tuple[float, float]] = {
    "usb_c":      (-32.25, CONFIG.outer_h_mm / 2.0),
    "pwr_switch": (-22.25, CONFIG.outer_h_mm / 2.0),
    "midi_in":    (-11.75, CONFIG.outer_h_mm / 2.0),
    "hp_out":     ( -0.25, CONFIG.outer_h_mm / 2.0),
}

# 6 accessible perimeter M2 back-in screw boss coordinates (no hidden sticker screw;
# all >= 2.75 mm from PCB edge, >= 3.4 mm from copper pads/tracks, clear of keys & encoders)
SCREW_BOSSES_XY: List[Tuple[float, float]] = [
    (-73.0,  40.5),   # H1: Top-Left
    (  7.5,  40.8),   # H2: Top-Mid (between J_HP and enc_knob1)
    ( 74.0,  41.4),   # H3: Top-Right
    (-73.0, -40.8),   # H4: Bot-Left
    (  0.0, -41.1),   # H5: Bot-Mid (centered between key_f4 and key_g4)
    ( 73.0, -40.8),   # H6: Bot-Right
]
