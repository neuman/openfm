# SPDX-License-Identifier: Apache-2.0
"""OpenFM-1 parametric single-source-of-truth model entry for NopeKit.

Every artifact — watertight 3D CAD solids, print-oriented PETG/TPU STLs & 3MF,
ergonomic control GLB, routed 4-layer KiCad 9.0.9 PCB + matching schematic +
JLCPCB CPL, vendor land drawings, 5-unit BOM, and thermal power states — is
generated from CONFIG in model/openfm1_spec.py.
"""
from __future__ import annotations

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from bom_builder import build_bom  # noqa: E402
from cad_builder import build_cad  # noqa: E402
from openfm1_spec import (  # noqa: E402
    CONFIG,
    OpenFM1Config,
    control_layout,
)
from pcb_builder import build_pcb  # noqa: E402


def build(config: OpenFM1Config = CONFIG) -> dict:
    """Build all OpenFM-1 physical artifacts and return the complete NopeKit projection."""
    out_dir = os.path.join(_ROOT, "build")
    os.makedirs(out_dir, exist_ok=True)

    cad = build_cad(out_dir, config)
    pcb = build_pcb(out_dir, config)
    sourcing = build_bom(config)
    controls = control_layout(config)

    # ---- Hand-ergonomics slab layout (derived directly from control_layout) ----
    # FM-1 is a flat pocket slab held at its short edges: declare grips honestly as kind="slab"
    # per hand-ergonomics/PACK.md so ergo.layout_agrees verifies all 49 drawn caps against CAD.
    hand_grips = [
        {
            "id": "left",
            "kind": "slab",
            "centre": [-config.outer_w_mm / 2.0, -5.0, config.top_shell_z_top / 2.0],
            "hand_axis": [0.35, 0.85, -0.39],
        },
        {
            "id": "right",
            "kind": "slab",
            "centre": [config.outer_w_mm / 2.0, -5.0, config.top_shell_z_top / 2.0],
            "hand_axis": [-0.35, 0.85, -0.39],
        },
    ]
    hand_controls = []
    for cid, c in controls.items():
        x, y = c["xy"]
        hand_controls.append({
            "id": cid,
            "at": [round(x, 3), round(y, 3), round(c["top_z"], 3)],
            "normal": list(c["normal"]),
            "operated_by": [{"grip": c["grip"], "digit": "thumb"}],
        })

    # ---- Thermal sealed-handheld shell skin model (derived from CAD dimensions) ----
    L_m = config.outer_w_mm / 1000.0
    W_m = config.outer_h_mm / 1000.0
    H_m = (config.top_shell_z_top - config.bottom_shell_z_min) / 1000.0
    shell_area_m2 = round(2.0 * (L_m * W_m + L_m * H_m + W_m * H_m), 5)

    # ---- Primary print part metrics for fdm-print ----
    primary = cad["primary_print_part"]
    primary_bbox = cad["part_bboxes"][primary]
    primary_vol = cad["part_vols"][primary]
    primary_area = cad["part_areas"][primary]

    # ---- Projection dictionary consumed by all 6 packs + fm1.netlist_parity ----
    proj: dict = {
        # Provenance / spec parameters (grounded by inputs/ extractions)
        "soc_part": "JieLi AC7911BA (QFN-48, LCSC C42389637)",
        "key_count": 27,
        "button_count": 14,
        "encoder_count": 7,
        "switch_count": 41,
        "matrix_cols": 11,
        "matrix_rows": 6,
        "display_res": "240x240",
        "display_driver": "ST7789V",
        "audio_dac": "Cirrus Logic CS4344",
        "audio_sample_rate": 44117.65,
        "crystal_mhz": 24.0,
        "battery_mah": 2000,
        "speaker_dia_mm": config.speaker_dia_mm,
        "battery_dim_mm": list(config.lipo_dim_mm),
        "flash_internal": True,
        "enclosure_dims": [config.outer_w_mm, config.outer_h_mm, config.total_height_mm],

        # ---- cad-solid pack ----
        "meshes": cad["meshes"],
        "assembly_glb": cad["assembly_glb"],
        "assembly_bbox_mm": cad["assembly_bbox_mm"],
        "assembly_bbox_limit_mm": [163.0, 98.0, 30.0],
        "assembly_volume_mm3": cad["assembly_volume_mm3"],
        "assembly_volume_limit_mm3": 250000.0,
        "assembly_com_mm": cad["assembly_com_mm"],
        "process_min_wall_mm": 0.8,
        "wall_exempt_parts": {
            "inserts_set": "COTS machined M2x4.0 brass heat-set inserts (OD 3.2 mm / ID 2.0 mm); not an FDM-printed wall",
            "screws_set": "COTS ISO 7380 M2x14 stainless steel button-head screws; not an FDM-printed wall",
        },
        "part_min_wall_by_part": {
            "top_shell": 1.6,
            "bottom_shell": 1.6,
            "tpu_keymat": 0.8,
            "tpu_feet": 0.8,
            "knobs_set": 1.6,
            "main_pcb": 1.2,
            "tft_module": 2.0,
            "lipo_battery": 4.0,
            "speaker_28mm": 3.0,
        },
        "clearance_pairs": [
            {
                "pair": ["lipo_battery", "main_pcb"],
                "reason": "1.3 mm LiPo pouch swelling allowance below mainboard PCB",
            },
            {
                "pair": ["speaker_28mm", "main_pcb"],
                "reason": "3.0 mm clearance between 28 mm speaker magnet and PCB underside",
            },
            {
                "pair": ["tft_module", "main_pcb"],
                "reason": "0.6 mm clearance between 1.54-inch TFT backplate and PCB top SMD components",
            },
            {
                "pair": ["knobs_set", "top_shell"],
                "reason": "0.5 mm vertical skirt clearance so rotary knobs turn freely without rubbing PETG shell",
            },
        ],
        "mating_pairs": [
            {"pair": ["tpu_feet", "bottom_shell"], "reason": "TPU anti-slip feet bonded to bottom exterior"},
            {"pair": ["bottom_shell", "lipo_battery"], "reason": "LiPo pouch seated in bottom shell cradle"},
            {"pair": ["bottom_shell", "speaker_28mm"], "reason": "28 mm speaker seated in bottom acoustic chamber"},
            {"pair": ["bottom_shell", "main_pcb"], "reason": "Mainboard bolted onto 6 integral bottom-shell standoffs"},
            {"pair": ["bottom_shell", "top_shell"], "reason": "Upper and lower PETG shells mate at Z=10.5 mm split line"},
            {"pair": ["main_pcb", "tpu_keymat"], "reason": "TPU keymat rests cleanly on 41 SMD soft-touch switch actuators"},
            {"pair": ["top_shell", "tpu_keymat"], "reason": "Top shell underside clamps TPU keymat retention flange"},
            {"pair": ["top_shell", "tft_module"], "reason": "1.54-inch TFT seated flush behind top-shell display bezel"},
            {"pair": ["main_pcb", "knobs_set"], "reason": "8 printed knob caps press-fit onto encoder/pot shafts"},
            {"pair": ["bottom_shell", "screws_set"], "reason": "6 back-in ISO 7380 M2x14 stainless button-head screws seat in recessed 44-deg bottom wells"},
            {"pair": ["top_shell", "inserts_set"], "reason": "6 M2x4.0 brass heat-set inserts melt-fit into top-shell downstand boss pilot bores"},
            {"pair": ["inserts_set", "screws_set"], "reason": "6 M2x14 button-head screws thread 4.0 mm into top-shell brass heat-set inserts"},
        ],
        "max_mating_gap_mm": 0.15,

        # ---- fdm-print pack (all print-oriented STLs laid flat at Z=0!) ----
        "mesh_path": cad["print_mesh_paths"][primary],
        "mesh_paths": cad["print_mesh_paths"],
        "part_bbox_mm": [round(v, 3) for v in primary_bbox],
        "part_volume_mm3": round(primary_vol, 2),
        "surface_area_mm2": round(primary_area, 2),
        "part_min_wall_mm": config.petg_wall_mm,
        "part_min_floor_mm": config.petg_wall_mm,
        "part_min_wall_mm_by_part": {
            "top_shell_petg": 2.0,
            "bottom_shell_petg": 2.0,
            "keymat_tpu95a": 1.6,
            "knobs_petg": 2.0,
        },
        "bed_x_mm": config.bed_mm[0],
        "bed_y_mm": config.bed_mm[1],
        "bed_z_mm": config.bed_mm[2],
        "brim_mm": config.brim_mm,
        "nozzle_d_mm": config.nozzle_d_mm,
        "extrusion_width_mm": config.extrusion_width_mm,
        "layer_height_mm": config.layer_height_mm,
        "perimeters": config.perimeters,
        "infill_fraction": 0.25,
        "print_speed_mm_s": 60.0,
        "filament_density_g_cm3": 1.27,
        "max_print_time_h": 8.0,
        "max_filament_g": 250.0,
        "build_axis": [0.0, 0.0, 1.0],
        "load_axis": [1.0, 0.0, 0.0],
        "utilisation": 0.35,
        "utilisation_kind": "stress",
        "layer_normal_strength_ratio": 0.55,
        "layer_normal_modulus_ratio": 0.85,
        "overhang_limit_deg": 45.0,
        "overhang_area_allow_frac": 0.005,
        "overhang_tessellation_tol_deg": 0.5,
        "bridge_ceiling_deg": 80.0,
        "max_bridge_mm": 15.0,
        "max_cantilever_mm": 2.0,
        "supports_by_part": {},

        # ---- hand-ergonomics pack ----
        "hand_grips": hand_grips,
        "hand_controls": hand_controls,
        "hand_user_age_min_years": 18,
        "hand_layout_scene": cad["ergo_glb"],

        # ---- pcb-kicad pack ----
        "pcb_board": pcb["pcb_board"],
        "pcb_schematic": pcb["pcb_schematic"],
        "pcb_drc_severity": "all",
        "pcb_erc_severity": "all",
        "pcb_fab": "jlcpcb",
        "pcb_fab_service": "standard",
        "pcb_drc_timeout_s": 120.0,
        "pcb_copper_oz_outer": 1.0,
        "pcb_copper_oz_inner": 0.5,
        "pcb_temp_rise_limit_c": 10.0,
        "pcb_net_currents_a": {
            "VBUS": 0.50,
            "VSYS": 0.60,
            "VBAT_SW": 0.50,
            "CELL_P": 0.60,
            "CELL_N": 0.60,
            "3V3": 0.35,
            "GND": 0.60,
        },
        "pcb_pin_names_ignore": ["NC", "DNC", "N.C.", "N/C", "~", ""],
        "pcb_pin_names_series": {},
        "pcb_land_drawings": pcb["land_drawings"],
        "pcb_antennas": {
            "wifi_ble_2g4": {
                "board": pcb["pcb_board"],
                "ref": "AE1",
                "value": "2450AT18A100",
                "keepout": {"rule_area": "RF_ANT_KEEPOUT"},
                "own_nets": ["RF_ANT", "RF_STUB"],
                "source": "Johanson 2450AT18A100 2.4 GHz ceramic chip antenna datasheet clearance area kept free of copper on all 4 layers",
            }
        },
        "pcb_usbc": {
            "usb_main": {
                "board": pcb["pcb_board"],
                "ref": "J_USB",
                "value": "TYPE-C-31-M-12",
                "role": "sink",
                "usb2": True,
                "reads_rp": False,
                "cc_resistor_tol_pct": 1,
                "source": "HRO TYPE-C-31-M-12 (LCSC C165948) 16-pin USB-C sink with R_CC1/R_CC2 5.1k 1% to GND and USB 2.0 D+/D- joined across A/B rows; MCP73833 R_PROG=2.4k 1% caps max draw at 1100/2376 = 0.463 A <= 500 mA USB 2.0 default",
            }
        },
        "pcb_batteries": {
            "main_lipo": {
                "board": pcb["pcb_board"],
                "terminals": {"ref": "J_BATT", "value": "DTP704060_2000mAh", "pos": "1", "neg": "2"},
                "chemistry": "li-ion",
                "series": 1,
                "parallel": 1,
                "cell": {
                    "upper_charge_v": 4.25,
                    "discharge_v_min": 2.50,
                    "charge_a_max": 2.00,
                    "charge_temp_c": [0, 45],
                    "short_a": [10.0, 35.0],
                },
                "source": "DTP704060 3.7 V 2000 mAh 1S Li-polymer pouch cell (stock FM-1 cell spec): 4.20 +- 0.05 V charge ceiling, 1.0 C (2.0 A) max charge, 2.5 V discharge floor, 0-45 C charge window, 3-pin JST-PH with internal 10k B4250 NTC",
            }
        },
        "pcb_protectors": {
            "charger": {
                "battery": "main_lipo",
                "kind": "charger",
                "where": "board",
                "board": pcb["pcb_board"],
                "ref": "U_CHG",
                "value": "MCP73833-AMI/UN",
                "functions": {
                    "charge_v": {"v_reg_v": [4.168, 4.232], "per_cell": False},
                    "charge_a": {"prog": {"ref": "R_PROG", "k_v": [900, 1100], "r_tol_pct": 1}},
                    "charge_temp": {
                        "sense": {
                            "pin": "8",
                            "kind": "current",
                            "i_a": [4.7e-05, 5.3e-05],
                            "cold_v": [1.20, 1.26],
                            "hot_v": [0.235, 0.265],
                        },
                        "ntc": {
                            "ref": "TH_BAT",
                            "value": "NTC 10k B4250",
                            "r25_ohm": 10000,
                            "r25_tol_pct": 1,
                            "beta_k": 4250,
                            "beta_pair_c": [25, 85],
                            "beta_tol_pct": 1,
                        },
                    },
                    "safety_timer": False,
                },
                "source": "Microchip MCP73833/4 datasheet DS22005B: VREG 4.168-4.232 V, IREG = 1000 V / R_PROG (2.4k 1% -> 0.463 A max), THERM pin 8 47-53 uA with 10k B4250 NTC for 0-45 C hardware charge window",
            },
            "protector": {
                "battery": "main_lipo",
                "kind": "protector",
                "where": "board",
                "board": pcb["pcb_board"],
                "ref": "U_PROT",
                "value": "AP9101CK",
                "functions": {
                    "overcharge_v": {
                        "v_max": 4.35,
                        "per_cell": True,
                        "sense": {"pin": "2", "through": ["F_BAT", "R_PVDD"]},
                        "acts": {
                            "pin": "5",
                            "switch": {"ref": "Q_PROT", "value": "FDS6890A", "control": "4", "path": ["1", "3"]},
                        },
                    },
                    "overdischarge_v": {
                        "v_min": 2.85,
                        "per_cell": True,
                        "sense": {"pin": "2", "through": ["F_BAT", "R_PVDD"]},
                        "acts": {
                            "pin": "4",
                            "switch": {"ref": "Q_PROT", "value": "FDS6890A", "control": "2", "path": ["1", "3"]},
                        },
                    },
                },
                "source": "Diodes Inc AP9101CK 1S Li-Ion protector + FDS6890A dual N-MOSFET on CELL_N return: OV <= 4.35 V, UV >= 2.85 V",
            },
            "pack_pcm": {
                "battery": "main_lipo",
                "kind": "pack-pcm",
                "where": "in-pack",
                "functions": {
                    "overcharge_v": {"v_max": 4.30, "per_cell": True},
                    "overdischarge_v": {"v_min": 2.50, "per_cell": True},
                },
                "source": "Internal 1S LiPo pouch protection PCB (standard DTP704060 pack PCM: OV 4.30 V, UV 2.50 V)",
            },
            "fuse": {
                "battery": "main_lipo",
                "kind": "fuse",
                "where": "board",
                "board": pcb["pcb_board"],
                "ref": "F_BAT",
                "value": "SF-1206F075",
                "functions": {
                    "trip": {
                        "kind": "fuse",
                        "terminal": "pos",
                        "path_pins": ["1", "2"],
                        "hold_a": 0.75,
                        "trip_a": 1.50,
                        "trip_max_s": [[8.0, 0.001]],
                        "interrupt_a": 50.0,
                    }
                },
                "source": "Bourns SF-1206F075 1206 fast-acting thin-film SMD fuse: 0.75 A rated, 1.50 A (200%) trip, <= 1 ms open at 8 A, 50 A @ 32 V DC interrupt rating (protects 0.22 mm 1 oz Cu VSYS trace adiabatically)",
            },
        },
        "pcb_conductors": {
            "vsys_bus": {
                "battery": "main_lipo",
                "board": pcb["pcb_board"],
                "kind": "track",
                "net": "VSYS",
                "start_c": 45.0,
                "limit_c": 130.0,
                "continuous_rise_c": 30.0,
                "protected_by": ["fuse"],
                "source": "VSYS 0.22 mm 1 oz outer-layer copper bus downstream of F_BAT (IPC-2221 30 C continuous rating, FR4 Tg 130 C adiabatic ceiling)",
            },
        },
        "pcb_matings": {
            "batt_pack": {
                "a": {"board": pcb["pcb_board"], "ref": "J_BATT", "value": "DTP704060_2000mAh"},
                "b": {"battery": "main_lipo"},
                "modes": [],
                "source": "Keyed 3-pin JST-PH (B3B-PH-K) battery header mates only with the keyed 3-pin JST-PH pigtail of the DTP704060 2000 mAh cell; 2-pin JST-PH speaker header (J_SPK, B2B-PH-K) has a physically incompatible housing width and cannot mate",
            },
            "usb_cable": {
                "a": {"board": pcb["pcb_board"], "ref": "J_USB", "value": "TYPE-C-31-M-12"},
                "b": {"external": "USB Type-C host/charger plug"},
                "modes": [],
                "source": "USB Type-C 16-pin sink receptacle is symmetric and reversible by specification; cannot be mis-mated or inserted reversed",
            },
            "lcd_fpc": {
                "a": {"board": pcb["pcb_board"], "ref": "J_LCD", "value": "FH12-10S-0.5SH"},
                "b": {"external": "1.54-inch ST7789 IPS TFT 10-pin 0.5 mm FPC ribbon"},
                "modes": [],
                "source": "Hirose FH12-10S-0.5SH 10-pin 0.5 mm bottom-contact ZIF FPC connector with 10-way stiffener slot; single-sided bottom contacts prevent reverse-orientation electrical contact and housing width prevents partial-pin shift",
            },
        },
        "pcb_rails": {
            "VBUS": {"board": pcb["pcb_board"], "net": "VBUS", "nominal_v": 5.0, "return": "GND", "source": "USB-C 5 V VBUS sink rail"},
            "VSYS": {"board": pcb["pcb_board"], "net": "VSYS", "nominal_v": 3.7, "return": "GND", "source": "1S LiPo + MCP73833 output rail"},
            "3V3":  {"board": pcb["pcb_board"], "net": "3V3",  "nominal_v": 3.3, "return": "GND", "source": "AP2112K-3.3 regulated logic rail"},
        },

        # ---- thermal-analytic pack (sealed handheld skin temperature) ----
        "shell_area_m2": shell_area_m2,
        "shell_length_m": round(L_m, 4),
        "shell_emissivity": 0.90,
        "shell_covered_fraction": 0.35,
        "shell_cooling": "sealed",
        "shell_ambient_c": 25.0,
        "heat_sources": {
            "ac7911ba_tft_audio": {
                "w": 0.95,
                "states": ["use", "charge-in-use"],
                "source": "Measured FM-1 full-load power (~250 mA @ 3.7 V = 0.93 W at 360 MHz + WiFi/BLE + ST7789 backlight + CS4344/speaker; 2000 mAh / 8-12 h battery life)",
            },
            "mcp73833_linear_charger": {
                "linear": {"vin_max_v": 5.5, "vout_min_v": 3.0, "i_max_a": 0.463},
                "states": ["charge", "charge-in-use"],
                "source": "MCP73833 worst-case fast-charge dissipation: VBUS 5.5 V max, VBAT 3.0 V precharge-to-fast knee, I_max 0.463 A (R_PROG 2.4k 1% upper corner)",
            },
            "lipo_i2r_charge": {
                "w": 0.026,
                "states": ["charge", "charge-in-use"],
                "source": "0.463 A^2 * 0.12 Ohm end-of-life cell ESR",
            },
            "lipo_i2r_discharge": {
                "w": 0.015,
                "states": ["use"],
                "source": "0.35 A^2 * 0.12 Ohm end-of-life cell ESR",
            },
            "standby_while_charging": {
                "w": 0.15,
                "states": ["charge"],
                "source": "Powered-off / standby charging quiescent draw",
            },
        },

        # ---- sourcing pack (5-unit small-batch <= $100/unit BOM) ----
        **sourcing,
    }
    return proj
