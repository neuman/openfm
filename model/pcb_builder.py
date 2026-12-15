# SPDX-License-Identifier: Apache-2.0
"""Parametric KiCad 9.0.9 PCB + Schematic generator for OpenFM-1.

Single-source-of-truth 4-layer JLCPCB-standard board (build/pcb/openfm1.kicad_pcb),
matching schematic (build/pcb/openfm1.kicad_sch), vendor land-pattern drawings,
and JLCPCB pick-and-place CPL — derived directly from model/openfm1_spec.py.
"""
from __future__ import annotations

import heapq
import json
import math
import os
import sys
from typing import Dict, List, Optional, Set, Tuple

import numpy as np
import pcbnew

_PCB_PROPOSERS = "/home/neuman/.gemini/config/plugins/nopekit/packs/pcb-kicad/proposers"
if _PCB_PROPOSERS not in sys.path:
    sys.path.insert(0, _PCB_PROPOSERS)
import _schematic as W  # noqa: E402

from openfm1_spec import (  # noqa: E402
    AC7911BA_PINMAP,
    CONFIG,
    FM1_ENC,
    FM1_LED_LINES,
    FM1_MATRIX_ROWS,
    SCREW_BOSSES_XY,
    TOP_EDGE_IO,
    OpenFM1Config,
    control_layout,
    device_to_pcb_xy,
    keymap_lookup,
)

FOOTPRINTS = "/usr/share/kicad/footprints"
SYMBOLS = "/usr/share/kicad/symbols"

# Measured KiCad 9 stock footprint shaft-center offsets from footprint origin (pin 1 / pin A):
EC11E_SHAFT_OFFSET = (7.25, 2.50)
CA9_SHAFT_OFFSET = (5.00, -2.50)


def _build_parts_and_nets(cfg: OpenFM1Config = CONFIG):
    """Return (parts, nets, no_connect, power_flags, keepout_rect) from openfm1_spec.py."""
    controls = control_layout(cfg)
    kmap = keymap_lookup()

    parts: List[Tuple[str, str, str, str, Tuple[float, float], float, str]] = []
    nets: Dict[str, Dict[str, str]] = {}
    no_connect: Dict[str, Tuple[str, ...]] = {}

    def add(ref, val, sym, fp, xy, rot=0.0, side="F.Cu", pin_nets=None, nc=()):
        parts.append((ref, val, sym, fp, (round(xy[0], 3), round(xy[1], 3)), rot, side))
        nets[ref] = dict(pin_nets or {})
        if nc:
            no_connect[ref] = tuple(nc)

    px_pwr, _ = device_to_pcb_xy(TOP_EDGE_IO["pwr_switch"][0], 0.0, cfg)
    px_usb, _ = device_to_pcb_xy(TOP_EDGE_IO["usb_c"][0], 0.0, cfg)
    px_midi, _ = device_to_pcb_xy(TOP_EDGE_IO["midi_in"][0], 0.0, cfg)
    px_hp, _ = device_to_pcb_xy(TOP_EDGE_IO["hp_out"][0], 0.0, cfg)

    # ---- 1. Core SoC: JieLi AC7911BA QFN-48 (6x6 mm at 58, 29 with open 5 mm fanout moat!) ----
    soc_xy = (58.0, 29.0)
    soc_nets = {str(pnum): net for pnum, (_pname, net) in AC7911BA_PINMAP.items()}
    soc_nc = []
    for pnum, (_pname, net) in list(AC7911BA_PINMAP.items()):
        if net.startswith("SIP_FL_") or net in ("AUX_DACL", "I2S_CLK_AUX"):
            soc_nets.pop(str(pnum), None)
            soc_nc.append(str(pnum))
    add(
        "U_SOC", "AC7911BA", "Connector_Generic:Conn_01x49",
        "Package_DFN_QFN:QFN-48-1EP_6x6mm_P0.4mm_EP4.2x4.2mm",
        soc_xy, 0.0, "F.Cu", soc_nets, tuple(soc_nc),
    )

    # 24 MHz crystal + load caps + L2 + decoupling placed outside U_SOC's 7.5 mm chevron fanout box!
    add("Y1", "24MHz", "Device:Crystal_GND24", "Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm",
        (42.5, 27.0), 0.0, "F.Cu", {"1": "XTAL_IN", "3": "XTAL_OUT", "2": "GND", "4": "GND"})
    add("C_X1", "18pF", "Device:C", "Capacitor_SMD:C_0603_1608Metric",
        (41.5, 22.0), 0.0, "F.Cu", {"1": "XTAL_IN", "2": "GND"})
    add("C_X2", "18pF", "Device:C", "Capacitor_SMD:C_0603_1608Metric",
        (41.5, 32.0), 0.0, "F.Cu", {"1": "XTAL_OUT", "2": "GND"})
    add("L2", "10uH", "Device:L", "Inductor_SMD:L_0805_2012Metric",
        (44.5, 36.5), 0.0, "F.Cu", {"1": "SW_1V4", "2": "CAP_VDC14"})
    add("C_SYS", "2.2uF", "Device:C", "Capacitor_SMD:C_0603_1608Metric",
        (37.5, 40.5), 0.0, "F.Cu", {"1": "CAP_SYSVDD", "2": "GND"})
    add("C_V14", "2.2uF", "Device:C", "Capacitor_SMD:C_0603_1608Metric",
        (43.0, 40.0), 0.0, "F.Cu", {"1": "CAP_VDC14", "2": "GND"})
    add("C_SOC1", "100nF", "Device:C", "Capacitor_SMD:C_0603_1608Metric",
        (51.0, 18.0), 0.0, "F.Cu", {"1": "3V3", "2": "GND"})
    add("C_SOC2", "100nF", "Device:C", "Capacitor_SMD:C_0603_1608Metric",
        (68.0, 22.5), 0.0, "F.Cu", {"1": "3V3", "2": "GND"})

    # 2.4 GHz WiFi/BLE Chip Antenna + all-layer keepout on open left board edge (x=0.5..3.5, y=45..54)
    add("AE1", "2450AT18A100", "Device:Antenna_Chip", "RF_Antenna:Johanson_2450AT18x100",
        (6.0, 49.5), 90.0, "F.Cu", {"1": "RF_ANT", "2": "RF_STUB"})
    add("C_RF", "1.5pF", "Device:C", "Capacitor_SMD:C_0603_1608Metric",
        (11.5, 49.5), 0.0, "F.Cu", {"1": "RF_STUB", "2": "GND"})
    keepout_rect = (0.5, 45.0, 3.5, 54.0)

    # ---- 2. Shift-Register Chain: 2x 74HC595 driving COL0..COL10 (/OE tied to PA2 LCD_BL_OE!) ----
    add("U_SR1", "74HC595", "74xx:74HC595", "Package_SO:SOIC-16_3.9x9.9mm_P1.27mm",
        (49.5, 47.0), 0.0, "F.Cu", {
            "14": "SR_SER", "11": "SR_SRCLK", "12": "SR_RCLK", "13": "LCD_BL_OE",
            "10": "3V3", "16": "3V3", "8": "GND", "9": "SR_QH_CHAIN",
            "15": "COL0", "1": "COL1", "2": "COL2", "3": "COL3",
            "4": "COL4", "5": "COL5", "6": "COL6", "7": "COL7",
        })
    add("U_SR2", "74HC595", "74xx:74HC595", "Package_SO:SOIC-16_3.9x9.9mm_P1.27mm",
        (64.0, 47.0), 0.0, "F.Cu", {
            "14": "SR_QH_CHAIN", "11": "SR_SRCLK", "12": "SR_RCLK", "13": "LCD_BL_OE",
            "10": "3V3", "16": "3V3", "8": "GND",
            "15": "COL8", "1": "COL9", "2": "COL10",
        }, ("3", "4", "5", "6", "7", "9"))
    add("C_SR1", "100nF", "Device:C", "Capacitor_SMD:C_0603_1608Metric",
        (56.8, 40.5), 0.0, "F.Cu", {"1": "3V3", "2": "GND"})
    add("C_SR2", "100nF", "Device:C", "Capacitor_SMD:C_0603_1608Metric",
        (56.8, 52.5), 0.0, "F.Cu", {"1": "3V3", "2": "GND"})

    # ---- 3. Display: 10-pin 0.5 mm FPC for 1.54" 240x240 ST7789 IPS TFT (SPI1) ----
    add("J_LCD", "FH12-10S-0.5SH", "Connector_Generic:Conn_01x10",
        "Connector_FFC-FPC:Hirose_FH12-10S-0.5SH_1x10-1MP_P0.50mm_Horizontal",
        (74.5, 37.5), 0.0, "F.Cu", {
            "1": "GND", "2": "LCD_DC", "3": "LCD_CS", "4": "LCD_SCK",
            "5": "LCD_MOSI", "6": "LCD_BL_OE", "7": "3V3", "8": "3V3",
            "9": "GND", "10": "GND",
        })

    # ---- 4. Audio Subsystem: CS4344 I2S DAC + LM4811 HP Amp (F.Cu) + LM386 Speaker Amp (B.Cu) ----
    add("U_DAC", "CS4344", "Audio:CS4344", "Package_SO:MSOP-10_3x3mm_P0.5mm",
        (76.5, 28.5), 0.0, "F.Cu", {
            "1": "I2S_SDIN", "2": "I2S_BCLK", "3": "I2S_LRCK", "4": "I2S_MCLK",
            "5": "DAC_VQ", "6": "DAC_FILT", "7": "DAC_L", "8": "GND",
            "9": "3V3", "10": "DAC_R",
        })
    # Keep C_VQ/C_FILT cleanly above/below U_DAC so left I2S side (x=66..74) is a wide-open highway!
    add("C_VQ", "1uF", "Device:C", "Capacitor_SMD:C_0603_1608Metric",
        (76.5, 34.0), 0.0, "B.Cu", {"1": "DAC_VQ", "2": "GND"})
    add("C_FILT", "1uF", "Device:C", "Capacitor_SMD:C_0603_1608Metric",
        (76.5, 23.0), 0.0, "B.Cu", {"1": "DAC_FILT", "2": "GND"})
    add("C_ACL", "10uF", "Device:C", "Capacitor_SMD:C_0603_1608Metric",
        (82.5, 25.5), 0.0, "F.Cu", {"1": "DAC_L", "2": "HP_IN_L"})
    add("C_ACR", "10uF", "Device:C", "Capacitor_SMD:C_0603_1608Metric",
        (82.5, 31.5), 0.0, "F.Cu", {"1": "DAC_R", "2": "HP_IN_R"})

    add("U_HP", "LM4811", "Amplifier_Audio:LM4811", "Package_SO:MSOP-10_3x3mm_P0.5mm",
        (82.0, 44.5), 0.0, "F.Cu", {
            "1": "HP_OUT_L", "2": "HP_IN_L", "3": "HP_BYP", "4": "3V3",
            "5": "GND", "6": "3V3", "7": "GND", "8": "HP_IN_R",
            "9": "HP_OUT_R", "10": "3V3",
        })
    add("C_HBYP", "1uF", "Device:C", "Capacitor_SMD:C_0603_1608Metric",
        (75.5, 49.5), 0.0, "F.Cu", {"1": "HP_BYP", "2": "GND"})
    # 3.5 mm TRS jacks (CUI SJ2-3593D-SMT: >= 0.20 mm silk-to-pad clearance for JLCPCB fab_rules!)
    add("J_HP", "SJ2-3593D-SMT", "Connector_Audio:AudioJack3_SwitchTR",
        "Connector_Audio:Jack_3.5mm_CUI_SJ2-3593D-SMT_Horizontal",
        (77.0, 12.5), 180.0, "F.Cu", {
            "S": "GND", "T": "HP_OUT_L", "R": "HP_OUT_R", "TN": "HP_DETECT",
        }, ("RN",))
    add("R_HPD", "10k", "Device:R", "Resistor_SMD:R_0603_1608Metric",
        (78.5, 23.0), 0.0, "F.Cu", {"1": "3V3", "2": "HP_DETECT"})

    # Speaker amp & 2-pin JST-PH speaker header on B.Cu (J_SPK in open strip y=50, clear of F.Cu!)
    add("R_SUM_L", "10k", "Device:R", "Resistor_SMD:R_0603_1608Metric",
        (96.0, 26.0), 0.0, "B.Cu", {"1": "HP_IN_L", "2": "SPK_IN"})
    add("R_SUM_R", "10k", "Device:R", "Resistor_SMD:R_0603_1608Metric",
        (96.0, 30.0), 0.0, "B.Cu", {"1": "HP_IN_R", "2": "SPK_IN"})
    add("U_SPK", "LM386", "Amplifier_Audio:LM386", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
        (106.0, 28.0), 0.0, "B.Cu", {
            "2": "GND", "3": "SPK_IN", "4": "GND", "5": "SPK_OUT",
            "6": "VBAT_SW", "7": "SPK_BYP",
        }, ("1", "8"))
    add("C_SBYP", "100nF", "Device:C", "Capacitor_SMD:C_0603_1608Metric",
        (115.0, 25.5), 0.0, "B.Cu", {"1": "SPK_BYP", "2": "GND"})
    add("C_SPK", "100uF", "Device:C", "Capacitor_SMD:C_0603_1608Metric",
        (115.0, 30.5), 0.0, "B.Cu", {"1": "SPK_OUT", "2": "SPK_P"})
    add("J_SPK", "JST_PH_2P_SPK", "Connector_Generic:Conn_01x02",
        "Connector_JST:JST_PH_B2B-PH-K_1x02_P2.00mm_Vertical",
        (110.0, 50.0), 0.0, "B.Cu", {"1": "SPK_P", "2": "GND"})

    # ---- 5. Optocoupled TRS Type-A MIDI-In -> PH8 (UART1 RX, 31250 baud) ----
    add("J_MIDI", "SJ2-3593D-SMT", "Connector_Audio:AudioJack3_SwitchTR",
        "Connector_Audio:Jack_3.5mm_CUI_SJ2-3593D-SMT_Horizontal",
        (64.5, 12.5), 180.0, "F.Cu", {"T": "MIDI_TIP", "R": "MIDI_RING", "S": "GND"}, ("TN", "RN"))
    add("R_MIDI1", "220", "Device:R", "Resistor_SMD:R_0603_1608Metric",
        (58.5, 11.5), 0.0, "B.Cu", {"1": "MIDI_TIP", "2": "MIDI_LED_A"})
    add("D_MIDI", "1N4148WS", "Device:D", "Diode_SMD:D_SOD-323",
        (58.5, 16.0), 0.0, "B.Cu", {"1": "MIDI_LED_A", "2": "MIDI_RING"})
    add("U_MIDI", "6N137", "Isolator:6N137", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
        (68.5, 19.5), 0.0, "B.Cu", {
            "2": "MIDI_LED_A", "3": "MIDI_RING", "5": "GND",
            "6": "MIDI_RX", "7": "3V3", "8": "3V3",
        }, ("1", "4"))
    add("R_MIDI2", "1k", "Device:R", "Resistor_SMD:R_0603_1608Metric",
        (76.5, 18.0), 0.0, "B.Cu", {"1": "3V3", "2": "MIDI_RX"})

    # ---- 6. USB-C Sink (F.Cu), Charger + Protector + LDO + Battery Header (B.Cu, just like stock FM-1!) ----
    add("J_USB", "TYPE-C-31-M-12", "Connector:USB_C_Receptacle_USB2.0_16P",
        "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12",
        (44.5, 6.5), 180.0, "F.Cu", {
            **{p: "VBUS" for p in ("A4", "A9", "B4", "B9")},
            **{p: "GND" for p in ("A1", "A12", "B1", "B12", "S1")},
            "A5": "CC1", "B5": "CC2",
            "A6": "USB_DP", "B6": "USB_DP",
            "A7": "USB_DM", "B7": "USB_DM",
        }, ("A8", "B8"))
    add("R_CC1", "5.1k", "Device:R", "Resistor_SMD:R_0603_1608Metric",
        (48.0, 17.5), 0.0, "F.Cu", {"1": "CC1", "2": "GND"})
    add("R_CC2", "5.1k", "Device:R", "Resistor_SMD:R_0603_1608Metric",
        (40.5, 17.5), 0.0, "F.Cu", {"1": "CC2", "2": "GND"})

    # Charger + Protector + LDO on B.Cu — strictly clear of ENC4 (x<=39.02) and U_SOC west corridor (y=23..29)!
    add("U_CHG", "MCP73833-AMI/UN", "Battery_Management:MCP73833-xxx-UN",
        "Package_SO:MSOP-10_3x3mm_P0.5mm",
        (44.5, 34.5), 0.0, "B.Cu", {
            "1": "VBUS", "2": "VBUS", "5": "GND", "6": "CHG_PROG",
            "8": "CHG_THERM", "9": "VSYS", "10": "VSYS",
        }, ("3", "4", "7"))
    add("R_PROG", "2.4k", "Device:R", "Resistor_SMD:R_0603_1608Metric",
        (41.0, 20.0), 0.0, "B.Cu", {"1": "CHG_PROG", "2": "GND"})
    add("C_CHG1", "10uF", "Device:C", "Capacitor_SMD:C_0603_1608Metric",
        (45.5, 20.0), 0.0, "B.Cu", {"1": "VBUS", "2": "GND"})
    add("C_CHG2", "10uF", "Device:C", "Capacitor_SMD:C_0603_1608Metric",
        (44.5, 40.5), 0.0, "B.Cu", {"1": "VSYS", "2": "GND"})
    add("TH_BAT", "NTC 10k B4250", "Device:Thermistor_NTC", "Resistor_SMD:R_0603_1608Metric",
        (40.5, 39.5), 0.0, "B.Cu", {"1": "CHG_THERM", "2": "GND"})

    add("J_BATT", "DTP704060_2000mAh", "Connector_Generic:Conn_01x03",
        "Connector_JST:JST_PH_B3B-PH-K_1x03_P2.00mm_Vertical",
        (37.5, 46.5), 0.0, "B.Cu", {"1": "CELL_P", "2": "CELL_N", "3": "CHG_THERM"})
    add("F_BAT", "SF-1206F075", "Device:Fuse", "Fuse:Fuse_1206_3216Metric",
        (49.5, 40.5), 0.0, "B.Cu", {"1": "CELL_P", "2": "VSYS"})

    add("U_PROT", "AP9101CK", "Battery_Management:AP9101CK", "Package_TO_SOT_SMD:SOT-23-5",
        (56.0, 52.5), 0.0, "B.Cu", {
            "1": "PROT_VM", "2": "PROT_VDD", "3": "CELL_N", "4": "PROT_DO", "5": "PROT_CO",
        })
    add("R_PVDD", "330", "Device:R", "Resistor_SMD:R_0603_1608Metric",
        (56.0, 41.5), 0.0, "B.Cu", {"1": "VSYS", "2": "PROT_VDD"})
    add("C_PVDD", "100nF", "Device:C", "Capacitor_SMD:C_0603_1608Metric",
        (63.0, 52.5), 0.0, "B.Cu", {"1": "PROT_VDD", "2": "CELL_N"})
    add("R_PVM", "2.7k", "Device:R", "Resistor_SMD:R_0603_1608Metric",
        (63.0, 41.5), 0.0, "B.Cu", {"1": "PROT_VM", "2": "GND"})
    add("Q_PROT", "FDS6890A", "Transistor_FET:FDS6890A", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
        (71.5, 53.0), 0.0, "B.Cu", {
            "1": "CELL_N", "2": "PROT_DO", "3": "GND", "4": "PROT_CO",
            "5": "FET_D", "6": "FET_D", "7": "FET_D", "8": "FET_D",
        })

    # Recessed/guarded slide power switch at top edge; U_LDO directly below SW_PWR on B.Cu
    # (leaves the entire U_SOC <-> U_DAC/J_LCD I2S+SPI corridor x=65..74 100% open on all 4 layers!)
    add("SW_PWR", "PCM12SMTR", "Switch:SW_SPDT", "Button_Switch_SMD:SW_SPDT_PCM12",
        (54.5, 4.5), 0.0, "F.Cu", {"1": "VSYS", "2": "VBAT_SW"}, ("3",))
    add("U_LDO", "AP2112K-3.3", "Regulator_Linear:AP2112K-3.3", "Package_TO_SOT_SMD:SOT-23-5",
        (52.5, 14.0), 0.0, "B.Cu", {
            "1": "VBAT_SW", "2": "GND", "3": "VBAT_SW", "5": "3V3",
        }, ("4",))
    add("C_LDO1", "10uF", "Device:C", "Capacitor_SMD:C_0603_1608Metric",
        (52.5, 9.5), 0.0, "B.Cu", {"1": "VBAT_SW", "2": "GND"})
    add("C_LDO2", "10uF", "Device:C", "Capacitor_SMD:C_0603_1608Metric",
        (52.5, 18.5), 0.0, "B.Cu", {"1": "3V3", "2": "GND"})
    add("R_BAT1", "100k", "Device:R", "Resistor_SMD:R_0603_1608Metric",
        (84.5, 36.5), 0.0, "B.Cu", {"1": "VBAT_SW", "2": "ADC_BATT"})
    add("R_BAT2", "100k", "Device:R", "Resistor_SMD:R_0603_1608Metric",
        (89.5, 36.5), 0.0, "B.Cu", {"1": "ADC_BATT", "2": "GND"})

    # ---- 7. 1 MASTER Potentiometer + 7 Quadrature Encoders (shaft-center compensated!) ----
    for cid, c in controls.items():
        if c["kind"] != "knob":
            continue
        px, py = device_to_pcb_xy(c["xy"][0], c["xy"][1], cfg)
        if c["role"] == "pot":
            add("RV_MASTER", "10k_B", "Device:R_Potentiometer",
                "Potentiometer_THT:Potentiometer_ACP_CA9-V10_Vertical",
                (px - CA9_SHAFT_OFFSET[0], py - CA9_SHAFT_OFFSET[1]),
                0.0, "F.Cu", {"1": "GND", "2": "ADC_MASTER", "3": "3V3"})
        else:
            enc_idx = int(c["role"].replace("enc", ""))
            col_a, row_a, col_b, _row_b = FM1_ENC[enc_idx]
            row_net_a = f"ROW_{FM1_MATRIX_ROWS[row_a]}"
            add(f"ENC{enc_idx}", "EC11E", "Device:RotaryEncoder",
                "Rotary_Encoder:RotaryEncoder_Alps_EC11E_Vertical_H20mm",
                (px - EC11E_SHAFT_OFFSET[0], py - EC11E_SHAFT_OFFSET[1]),
                0.0, "F.Cu", {
                    "C": row_net_a,
                    "A": f"ENC{enc_idx}_A",
                    "B": f"ENC{enc_idx}_B",
                })
            # Place encoder matrix diodes cleanly on B.Cu >= 10 mm from encoder center (zero THT silk overlap!)
            dy = 9.8 if py < 22.0 else 9.8
            add(f"D_E{enc_idx}A", "1N4148WS", "Device:D", "Diode_SMD:D_SOD-323",
                (px - 2.6, py + dy), 0.0, "B.Cu", {"1": f"COL{col_a}", "2": f"ENC{enc_idx}_A"})
            add(f"D_E{enc_idx}B", "1N4148WS", "Device:D", "Diode_SMD:D_SOD-323",
                (px + 2.6, py + dy), 0.0, "B.Cu", {"1": f"COL{col_b}", "2": f"ENC{enc_idx}_B"})

    # ---- 8. 41 Soft-Touch SMD Switches (EVQP2) + 41 Diodes (B.Cu) + 42 LEDs (F.Cu) ----
    for cid, c in controls.items():
        if c["kind"] == "knob":
            continue
        kid = int(c["key_id"])
        col_i, row_i = kmap[kid]
        row_net = f"ROW_{FM1_MATRIX_ROWS[row_i]}"
        col_net = f"COL{col_i}"
        led_net = f"LED_{FM1_LED_LINES[row_i]}"
        px, py = device_to_pcb_xy(c["xy"][0], c["xy"][1], cfg)
        tag = f"B{kid}" if kid < 14 else f"K{kid - 14}"
        mid_net = f"SWM_{tag}"

        add(f"SW_{tag}", f"EVQP2_{c['label']}", "Switch:SW_Push",
            "Button_Switch_SMD:SW_SPST_EVQP2_ShortPushTravel_H2.5mm",
            (px, py), 0.0, "F.Cu", {"1": row_net, "2": mid_net})
        add(f"D_{tag}", "1N4148WS", "Device:D", "Diode_SMD:D_SOD-323",
            (px, py + 3.8), 0.0, "B.Cu", {"1": col_net, "2": mid_net})
        add(f"LED_{tag}", "LED_W", "Device:LED", "LED_SMD:LED_0603_1608Metric",
            (px, py - 3.6), 0.0, "F.Cu", {"2": led_net, "1": col_net})

    play_c = controls["btn_play"]
    ppx, ppy = device_to_pcb_xy(play_c["xy"][0], play_c["xy"][1], cfg)
    add("LED_PLAY_G", "LED_G", "Device:LED", "LED_SMD:LED_0603_1608Metric",
        (ppx + 3.8, ppy - 3.6), 0.0, "F.Cu", {"2": "LED_PA9", "1": "COL8"})

    power_flags = ("VBUS", "GND", "CELL_N", "PROT_VDD", "VBAT_SW")
    return parts, nets, no_connect, power_flags, keepout_rect


# ---------------------------------------------------------------------------
# Strict DRC-Clean 0.35 mm Grid 2-Layer Signal Router (Signal First, Planes After)
# ---------------------------------------------------------------------------

def _seg_dist_sq(ax: float, ay: float, bx: float, by: float, cx: float, cy: float, dx: float, dy: float) -> float:
    """Minimum squared Euclidean distance between 2D segments AB and CD."""
    def pt_seg_sq(px, py, x1, y1, x2, y2):
        vx, vy = x2 - x1, y2 - y1
        l2 = vx * vx + vy * vy
        if l2 < 1e-12:
            return (px - x1) ** 2 + (py - y1) ** 2
        t = max(0.0, min(1.0, ((px - x1) * vx + (py - y1) * vy) / l2))
        qx, qy = x1 + t * vx, y1 + t * vy
        return (px - qx) ** 2 + (py - qy) ** 2

    # Check proper intersection
    def ccw(x1, y1, x2, y2, x3, y3):
        return (x2 - x1) * (y3 - y1) - (y2 - y1) * (x3 - x1)

    d1 = ccw(ax, ay, bx, by, cx, cy)
    d2 = ccw(ax, ay, bx, by, dx, dy)
    d3 = ccw(cx, cy, dx, dy, ax, ay)
    d4 = ccw(cx, cy, dx, dy, bx, by)
    if ((d1 > 0 and d2 < 0) or (d1 < 0 and d2 > 0)) and ((d3 > 0 and d4 < 0) or (d3 < 0 and d4 > 0)):
        return 0.0
    return min(
        pt_seg_sq(ax, ay, cx, cy, dx, dy),
        pt_seg_sq(bx, by, cx, cy, dx, dy),
        pt_seg_sq(cx, cy, ax, ay, bx, by),
        pt_seg_sq(dx, dy, ax, ay, bx, by),
    )


def _route_board(
    board: pcbnew.BOARD,
    cfg: OpenFM1Config,
    keepout_rect: Tuple[float, float, float, float],
    plane_nets: Set[str] = frozenset({"GND", "3V3"}),
) -> dict:
    """Route all signal & power nets on 4 routing layers (F.Cu, B.Cu, In2.Cu, In3.Cu)
    with solid In1.Cu GND and In4.Cu 3V3 planes on a 0.40 mm grid (6-layer JLCPCB ENIG stackup)."""
    mm = pcbnew.FromMM
    to_mm = pcbnew.ToMM

    w_mm, h_mm = cfg.pcb_w_mm, cfg.pcb_h_mm
    grid = 0.40
    nx = int(math.floor(w_mm / grid)) + 1
    ny = int(math.floor(h_mm / grid)) + 1

    # 4 routing layers: 0=F.Cu (H), 1=B.Cu (V), 2=In2.Cu (H inner), 3=In3.Cu (V inner)
    LAYER_IDS = (pcbnew.F_Cu, pcbnew.B_Cu, pcbnew.In2_Cu, pcbnew.In3_Cu)
    ALL_LY = (0, 1, 2, 3)
    occ = np.zeros((4, nx, ny), dtype=np.int32)
    via_occ = np.zeros((nx, ny), dtype=np.int32)
    placed_vias: Dict[Tuple[int, int], int] = {}
    placed_segs: List[List[Tuple[int, float, float, float, float, float]]] = [[], [], [], []]

    # Hard-block 1.4 mm board border (4 grid cells)
    bdr = 4
    occ[:, :bdr, :] = -1
    occ[:, -bdr:, :] = -1
    occ[:, :, :bdr] = -1
    occ[:, :, -bdr:] = -1
    via_occ[:bdr, :] = -1
    via_occ[-bdr:, :] = -1
    via_occ[:, :bdr] = -1
    via_occ[:, -bdr:] = -1

    # Hard-block RF antenna keepout + 0.8 mm margin on ALL 3 routing layers + vias
    kx0, ky0, kx1, ky1 = keepout_rect
    gx0, gy0 = max(0, int(math.floor((kx0 - 0.8) / grid))), max(0, int(math.floor((ky0 - 0.8) / grid)))
    gx1, gy1 = min(nx - 1, int(math.ceil((kx1 + 0.8) / grid))), min(ny - 1, int(math.ceil((ky1 + 0.8) / grid)))
    occ[:, gx0:gx1 + 1, gy0:gy1 + 1] = -1
    via_occ[gx0:gx1 + 1, gy0:gy1 + 1] = -1

    # Hard-block the 6 concentric Ø2.4 mm M2 mounting holes (+ 0.6 mm copper clearance = 1.8 mm radius)
    mh_r_mm = cfg.screw_hole_r_mm + 0.60
    mh_cells = int(math.ceil(mh_r_mm / grid))
    for bx, by in SCREW_BOSSES_XY:
        mkx, mky = device_to_pcb_xy(bx, by, cfg)
        mgx, mgy = int(round(mkx / grid)), int(round(mky / grid))
        for ddx in range(-mh_cells, mh_cells + 1):
            for ddy in range(-mh_cells, mh_cells + 1):
                ix, iy = mgx + ddx, mgy + ddy
                if 0 <= ix < nx and 0 <= iy < ny:
                    if math.hypot(ix * grid - mkx, iy * grid - mky) <= mh_r_mm:
                        occ[:, ix, iy] = -1
                        via_occ[ix, iy] = -1

    pad_by_net: Dict[str, List[pcbnew.PAD]] = {}
    pad_rects: List[Tuple[int, int, float, float, float, float]] = []
    fp_centers: Dict[str, Tuple[float, float]] = {}

    for fp in board.GetFootprints():
        bb_fp = fp.GetBoundingBox(False, False)
        fp_centers[fp.GetReference()] = (to_mm(bb_fp.GetCenter().x), to_mm(bb_fp.GetCenter().y))
        for pad in fp.Pads():
            nname = pad.GetNetname()
            ncode = pad.GetNetCode()
            if nname:
                pad_by_net.setdefault(nname, []).append(pad)
            pos = pad.GetPosition()
            px, py = to_mm(pos.x), to_mm(pos.y)
            bb = pad.GetBoundingBox()
            hw = to_mm(bb.GetWidth()) / 2.0
            hh = to_mm(bb.GetHeight()) / 2.0
            is_tht = pad.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH)
            # bit0=F.Cu, bit1=B.Cu, bit2=In2.Cu, bit3=In3.Cu (THT drills through all 4 routing layers!)
            lmask = 15 if is_tht else (1 if pad.IsOnLayer(pcbnew.F_Cu) else 2)
            pad_rects.append((lmask, ncode, px - hw, py - hh, px + hw, py + hh))

            margin = 0.22
            ix0, iy0 = max(0, int(math.floor((px - hw - margin) / grid))), max(0, int(math.floor((py - hh - margin) / grid)))
            ix1, iy1 = min(nx - 1, int(math.ceil((px + hw + margin) / grid))), min(ny - 1, int(math.ceil((py + hh + margin) / grid)))
            layers = ALL_LY if is_tht else (0 if lmask == 1 else 1,)
            for ly in layers:
                occ[ly, ix0:ix1 + 1, iy0:iy1 + 1] = -1
            vm = 0.48
            vx0, vy0 = max(0, int(math.floor((px - hw - vm) / grid))), max(0, int(math.floor((py - hh - vm) / grid)))
            vx1, vy1 = min(nx - 1, int(math.ceil((px + hw + vm) / grid))), min(ny - 1, int(math.ceil((py + hh + vm) / grid)))
            via_occ[vx0:vx1 + 1, vy0:vy1 + 1] = -1

    def seg_clear(
        p1: Tuple[float, float], p2: Tuple[float, float], ly: int, ncode: int, hw_seg: float,
        check_segs: bool = True,
    ) -> bool:
        """Exact clearance check of segment p1->p2 against all foreign pads, vias, and placed segments."""
        x1, y1 = p1
        x2, y2 = p2
        bit = 1 << ly
        clr = hw_seg + 0.165
        smin_x, smax_x = min(x1, x2) - clr, max(x1, x2) + clr
        smin_y, smax_y = min(y1, y2) - clr, max(y1, y2) + clr
        seg_len = math.hypot(x2 - x1, y2 - y1)
        n_samp = max(4, int(math.ceil(seg_len / 0.12)))
        for lmask, pcode, rx0, ry0, rx1, ry1 in pad_rects:
            if not (lmask & bit) or (pcode == ncode and ncode > 0):
                continue
            if smax_x < rx0 or smin_x > rx1 or smax_y < ry0 or smin_y > ry1:
                continue
            for si in range(n_samp + 1):
                t = si / n_samp
                sx = x1 + (x2 - x1) * t
                sy = y1 + (y2 - y1) * t
                dx = max(rx0 - sx, 0.0, sx - rx1)
                dy = max(ry0 - sy, 0.0, sy - ry1)
                if math.hypot(dx, dy) < clr:
                    return False
        vclr = 0.25 + hw_seg + 0.165
        vclr2 = vclr * vclr
        for (vgx, vgy), vcode in placed_vias.items():
            if vcode == ncode:
                continue
            vx, vy = vgx * grid, vgy * grid
            if vx < min(x1, x2) - vclr or vx > max(x1, x2) + vclr:
                continue
            if vy < min(y1, y2) - vclr or vy > max(y1, y2) + vclr:
                continue
            if _seg_dist_sq(x1, y1, x2, y2, vx, vy, vx, vy) < vclr2:
                return False
        if check_segs:
            for scode, ax, ay, bx, by, shw in placed_segs[ly]:
                if scode == ncode:
                    continue
                need = hw_seg + shw + 0.165
                if max(x1, x2) + need < min(ax, bx) or min(x1, x2) - need > max(ax, bx):
                    continue
                if max(y1, y2) + need < min(ay, by) or min(y1, y2) - need > max(ay, by):
                    continue
                if _seg_dist_sq(x1, y1, x2, y2, ax, ay, bx, by) < need * need:
                    return False
        return True

    def add_track(p1: Tuple[float, float], p2: Tuple[float, float], ly: int, net_item, width_mm: float):
        if math.hypot(p2[0] - p1[0], p2[1] - p1[1]) < 1e-4:
            return
        tr = pcbnew.PCB_TRACK(board)
        tr.SetStart(pcbnew.VECTOR2I(mm(p1[0]), mm(p1[1])))
        tr.SetEnd(pcbnew.VECTOR2I(mm(p2[0]), mm(p2[1])))
        tr.SetLayer(LAYER_IDS[ly])
        tr.SetWidth(mm(width_mm))
        tr.SetNet(net_item)
        board.Add(tr)
        placed_segs[ly].append((net_item.GetNetCode(), p1[0], p1[1], p2[0], p2[1], width_mm / 2.0))

    def can_use_via_cell(gx: int, gy: int, ncode: int) -> bool:
        if not (bdr <= gx < nx - bdr and bdr <= gy < ny - bdr):
            return False
        if (gx, gy) in placed_vias:
            return placed_vias[(gx, gy)] == ncode
        if via_occ[gx, gy] != 0:
            return False
        for ly in ALL_LY:
            if occ[ly, gx, gy] not in (0, ncode):
                return False
            # 0.45 mm via (r=0.225) + 0.11 mm track half-width + 0.15 mm clearance = 0.485 mm:
            # 4 cardinal neighbors (0.40 mm) must be clear; diagonals (0.566 mm) are strictly clear!
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                v = occ[ly, gx + dx, gy + dy]
                if v > 0 and v != ncode:
                    return False
        return True

    def place_via(gx: int, gy: int, net_item) -> bool:
        ncode = net_item.GetNetCode()
        if (gx, gy) in placed_vias:
            return placed_vias[(gx, gy)] == ncode
        v = pcbnew.PCB_VIA(board)
        v.SetPosition(pcbnew.VECTOR2I(mm(gx * grid), mm(gy * grid)))
        v.SetDrill(mm(0.25))
        v.SetWidth(mm(0.45))
        v.SetViaType(pcbnew.VIATYPE_THROUGH)
        v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
        v.SetNet(net_item)
        board.Add(v)
        placed_vias[(gx, gy)] = ncode
        # Via-to-via >= 0.80 mm (2 cells) -> copper gap 0.35 mm >> 0.15 mm, hole gap 0.55 mm >> 0.20 mm
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                ix, iy = gx + dx, gy + dy
                if 0 <= ix < nx and 0 <= iy < ny:
                    if dx == 0 and dy == 0:
                        via_occ[ix, iy] = ncode
                    else:
                        via_occ[ix, iy] = -1
        # Mark ONLY the via center in occ (never -2 on cardinal neighbors, which would trap our own net!).
        # Foreign-net cardinal clearance around vias is enforced dynamically in astar_to_set via placed_vias.
        for ly in ALL_LY:
            occ[ly, gx, gy] = ncode
        return True

    def escape_candidates(
        pad: pcbnew.PAD, ncode: int, width_mm: float = 0.15, max_cands: int = 8,
    ) -> List[Tuple[int, int, int, List[Tuple[float, float]], bool]]:
        """Return up to `max_cands` DRC-clean escape anchors (ly, gx, gy, pts, has_via_room),
        including via-capable anchors so a pad is never trapped inside a closed F.Cu island."""
        pos = pad.GetPosition()
        px, py = to_mm(pos.x), to_mm(pos.y)
        is_tht = pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH
        ly = 0 if (is_tht or pad.IsOnLayer(pcbnew.F_Cu)) else 1
        ref = pad.GetParentFootprint().GetReference()
        fcx, fcy = fp_centers.get(ref, (px, py))

        vx, vy = px - fcx, py - fcy
        if abs(vx) >= abs(vy):
            out_dir = (1.0 if vx >= 0 else -1.0, 0.0)
        else:
            out_dir = (0.0, 1.0 if vy >= 0 else -1.0)
        hw = width_mm / 2.0

        seen: Set[Tuple[int, int]] = set()
        normal_cands: List[Tuple[float, Tuple[int, int, int, List[Tuple[float, float]], bool]]] = []
        via_cands: List[Tuple[float, Tuple[int, int, int, List[Tuple[float, float]], bool]]] = []

        for dist_out in (0.0, 0.7, 1.2, 1.8, 2.6, 3.6, 4.8, 6.4):
            tip_x = px + out_dir[0] * dist_out
            tip_y = py + out_dir[1] * dist_out
            if dist_out > 0.05 and not seg_clear((px, py), (tip_x, tip_y), ly, ncode, hw):
                continue
            tx_g, ty_g = int(round(tip_x / grid)), int(round(tip_y / grid))
            for rad in range(0, 10):
                for dx in range(-rad, rad + 1):
                    for dy in range(-rad, rad + 1):
                        if rad > 0 and abs(dx) != rad and abs(dy) != rad:
                            continue
                        gx, gy = tx_g + dx, ty_g + dy
                        if (gx, gy) in seen or not (bdr <= gx < nx - bdr and bdr <= gy < ny - bdr):
                            continue
                        if occ[ly, gx, gy] not in (0, ncode):
                            continue
                        if (
                            ((gx, gy) in placed_vias and placed_vias[(gx, gy)] != ncode)
                            or ((gx + 1, gy) in placed_vias and placed_vias[(gx + 1, gy)] != ncode)
                            or ((gx - 1, gy) in placed_vias and placed_vias[(gx - 1, gy)] != ncode)
                            or ((gx, gy + 1) in placed_vias and placed_vias[(gx, gy + 1)] != ncode)
                            or ((gx, gy - 1) in placed_vias and placed_vias[(gx, gy - 1)] != ncode)
                        ):
                            continue
                        cand_xy = (gx * grid, gy * grid)
                        if not seg_clear((tip_x, tip_y), cand_xy, ly, ncode, hw):
                            continue
                        seen.add((gx, gy))
                        pts = [(px, py)]
                        if dist_out > 0.05:
                            pts.append((tip_x, tip_y))
                        pts.append(cand_xy)
                        sc = dist_out + math.hypot(cand_xy[0] - tip_x, cand_xy[1] - tip_y) * 1.2
                        v_ok = can_use_via_cell(gx, gy, ncode)
                        entry = (ly, gx, gy, pts, v_ok)
                        if v_ok:
                            via_cands.append((sc, entry))
                        else:
                            normal_cands.append((sc, entry))
                if len(via_cands) >= max_cands and len(normal_cands) >= max_cands:
                    break
            if len(via_cands) >= max_cands:
                break

        via_cands.sort(key=lambda t: t[0])
        normal_cands.sort(key=lambda t: t[0])
        # Interleave closest normal & via-capable anchors so direct routes stay short while vias are always tried!
        out: List[Tuple[int, int, int, List[Tuple[float, float]], bool]] = []
        i_v = i_n = 0
        while len(out) < max_cands and (i_v < len(via_cands) or i_n < len(normal_cands)):
            if i_v < len(via_cands):
                out.append(via_cands[i_v][1])
                i_v += 1
            if len(out) < max_cands and i_n < len(normal_cands):
                out.append(normal_cands[i_n][1])
                i_n += 1
        return out

    def mark_segment_occ(ly: int, gx1: int, gy1: int, gx2: int, gy2: int, ncode: int, wide: bool):
        sx = 1 if gx2 > gx1 else (-1 if gx2 < gx1 else 0)
        sy = 1 if gy2 > gy1 else (-1 if gy2 < gy1 else 0)
        cx, cy = gx1, gy1
        while True:
            occ[ly, cx, cy] = ncode
            if wide:
                for dx in (-1, 0, 1):
                    for dy in (-1, 0, 1):
                        if (dx or dy) and occ[ly, cx + dx, cy + dy] == 0:
                            occ[ly, cx + dx, cy + dy] = -2
            if cx == gx2 and cy == gy2:
                break
            cx += sx
            cy += sy

    def astar_to_set(
        start: Tuple[int, int, int],
        goals: Set[Tuple[int, int, int]],
        ncode: int,
        wide: bool,
        max_pop: int = 80000,
        allowed_layers: Tuple[int, ...] = (0, 1, 2, 3),
        respect_runways: bool = False,
        ripup_codes: Optional[Set[int]] = None,
    ):
        """True Steiner-tree weighted A* with optional soft-crossing mode for Rip-Up-and-Reroute."""
        sl, sx, sy = start
        if start in goals:
            return [start]
        goal_list = sorted(goals)
        sample = goal_list if len(goal_list) <= 16 else goal_list[:: max(1, len(goal_list) // 16)]

        h_mult = 22 if ripup_codes is not None else 16

        def heur(cl_: int, x_: int, y_: int) -> int:
            best = 10**9
            for gl_, gx_, gy_ in sample:
                d = h_mult * (abs(gx_ - x_) + abs(gy_ - y_)) + (0 if cl_ == gl_ else 25)
                if d < best:
                    best = d
            return best

        pq = [(heur(sl, sx, sy), 0, sl, sx, sy)]
        came: Dict[Tuple[int, int, int], Tuple[int, int, int]] = {}
        gcost: Dict[Tuple[int, int, int], int] = {start: 0}
        popped = 0
        while pq and popped < max_pop:
            _, cg, cl, cx, cy = heapq.heappop(pq)
            if (cl, cx, cy) in goals:
                path = [(cl, cx, cy)]
                cur = (cl, cx, cy)
                while cur in came:
                    cur = came[cur]
                    path.append(cur)
                path.reverse()
                return path
            if cg > gcost.get((cl, cx, cy), 10**9):
                continue
            popped += 1
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx_, ny_ = cx + dx, cy + dy
                if not (bdr <= nx_ < nx - bdr and bdr <= ny_ < ny - bdr):
                    continue
                extra_pen = 0
                if (cl, nx_, ny_) not in goals:
                    cval = occ[cl, nx_, ny_]
                    if cval != 0 and cval != ncode:
                        if ripup_codes is not None and cval in ripup_codes:
                            extra_pen += 65
                        else:
                            continue
                    # Enforce 0.45 mm via cardinal clearance against FOREIGN vias only (own net passes freely!)
                    via_blocked = False
                    for vx_, vy_ in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)):
                        vc = placed_vias.get((nx_ + vx_, ny_ + vy_))
                        if vc is not None and vc != ncode:
                            if ripup_codes is not None and vc in ripup_codes:
                                extra_pen += 85
                            else:
                                via_blocked = True
                                break
                    if via_blocked:
                        continue
                step = (10 if ((cl in (0, 2) and dy == 0) or (cl in (1, 3) and dx == 0)) else 13) + extra_pen
                # Strongly avoid foreign pre-escaped IC pin runways (+900 vs +40 via / +40 detour)!
                runway_owner = signal_runway_cells.get((cl, nx_, ny_))
                if runway_owner is not None and runway_owner != ncode:
                    step += 900
                ng = cg + step
                key = (cl, nx_, ny_)
                if ng < gcost.get(key, 10**9):
                    gcost[key] = ng
                    came[key] = (cl, cx, cy)
                    heapq.heappush(pq, (ng + heur(cl, nx_, ny_), ng, cl, nx_, ny_))
            via_ok = (
                can_use_via_cell_respecting_runways(cx, cy, ncode)
                if respect_runways
                else can_use_via_cell(cx, cy, ncode)
            )
            via_pen = 0
            if not via_ok and ripup_codes is not None:
                # Allow soft via crossing over reroutable signal nets when detecting blockers
                if (
                    bdr <= cx < nx - bdr and bdr <= cy < ny - bdr
                    and base_via_occ[cx, cy] == 0
                    and all(base_occ[l_, cx, cy] in (0, ncode) for l_ in ALL_LY)
                ):
                    via_ok = True
                    via_pen = 95
            if via_ok:
                # Strongly discourage dropping a via right beside a foreign IC pin runway!
                if not respect_runways and via_pen == 0:
                    for vdx in (-1, 0, 1):
                        for vdy in (-1, 0, 1):
                            ro = signal_runway_xy.get((cx + vdx, cy + vdy))
                            if ro is not None and ro != ncode:
                                via_pen = 900
                                break
                        if via_pen:
                            break
                for ol in allowed_layers:
                    if ol == cl:
                        continue
                    ng = cg + 40 + via_pen
                    key = (ol, cx, cy)
                    if ng < gcost.get(key, 10**9):
                        gcost[key] = ng
                        came[key] = (cl, cx, cy)
                        heapq.heappush(pq, (ng + heur(ol, cx, cy), ng, ol, cx, cy))
        return None

    def rasterize_stub_occ(
        ly: int, p1: Tuple[float, float], p2: Tuple[float, float], ncode: int,
        protect_end: Optional[Tuple[int, int]] = None,
    ):
        """Mark grid cells touched by an off-grid escape stub; add cardinal halo on diagonal stubs."""
        dist = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
        is_diag = abs(p2[0] - p1[0]) > 0.05 and abs(p2[1] - p1[1]) > 0.05
        steps = max(2, int(math.ceil(dist / (grid * 0.40))))
        for k in range(steps + 1):
            t = k / steps
            sx = p1[0] + (p2[0] - p1[0]) * t
            sy = p1[1] + (p2[1] - p1[1]) * t
            gx, gy = int(round(sx / grid)), int(round(sy / grid))
            if 0 <= gx < nx and 0 <= gy < ny:
                if occ[ly, gx, gy] == 0:
                    occ[ly, gx, gy] = ncode
                elif occ[ly, gx, gy] != ncode and (gx, gy) != protect_end:
                    occ[ly, gx, gy] = -1
                if is_diag and 1 <= k < steps - 2:
                    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                        ix, iy = gx + dx, gy + dy
                        if 0 <= ix < nx and 0 <= iy < ny and (ix, iy) != protect_end and occ[ly, ix, iy] == 0:
                            occ[ly, ix, iy] = -2

    power_nets = {"VBUS", "VSYS", "VBAT_SW", "CELL_P", "CELL_N", "3V3", "SPK_P", "SPK_OUT"}
    high_curr_nets = power_nets | {"GND"}

    # ---- Phase 0/0b anchor runway protection (layer-specific soft penalty in Phase 1 + via guard in Phase 0.5) ----
    signal_runway_cells: Dict[Tuple[int, int, int], int] = {}
    signal_runway_xy: Dict[Tuple[int, int], int] = {}
    temp_runway_occ: List[Tuple[int, int, int, int]] = []

    def reserve_runway(ly_r: int, gx_r: int, gy_r: int, ox_r: int, oy_r: int, ncode_r: int, is_plane: bool, steps_n: int = 3):
        if not is_plane:
            signal_runway_cells[(ly_r, gx_r, gy_r)] = ncode_r
            signal_runway_xy[(gx_r, gy_r)] = ncode_r
        for step_r in range(1, steps_n + 1):
            rx, ry = gx_r + ox_r * step_r, gy_r + oy_r * step_r
            if bdr <= rx < nx - bdr and bdr <= ry < ny - bdr:
                if not is_plane and occ[ly_r, rx, ry] == 0:
                    occ[ly_r, rx, ry] = ncode_r
                    temp_runway_occ.append((ly_r, rx, ry, ncode_r))
                if not is_plane:
                    signal_runway_cells[(ly_r, rx, ry)] = ncode_r
                    signal_runway_xy[(rx, ry)] = ncode_r

    def can_use_via_cell_respecting_runways(gx: int, gy: int, ncode: int) -> bool:
        if not can_use_via_cell(gx, gy, ncode):
            return False
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                owner = signal_runway_xy.get((gx + dx, gy + dy))
                if owner is not None and owner != ncode:
                    return False
        return True

    # ---- Phase 0: Nested 45-deg Chevron Pre-Fanout for ALL U_SOC QFN-48 pins (pins 1..48) ----
    # Keyed by (ref, pad_num) — NEVER id(pad) because pcbnew SWIG allocates fresh wrappers per call!
    pre_escaped: Dict[Tuple[str, str], Tuple[int, int, int]] = {}
    pre_escaped_codes: Dict[Tuple[int, int, int], int] = {}
    soc_fp = next((fp for fp in board.GetFootprints() if fp.GetReference() == "U_SOC"), None)
    if soc_fp is not None:
        scx, scy = fp_centers["U_SOC"]
        soc_x0 = int(math.floor((scx - 6.8) / grid))
        soc_x1 = int(math.ceil((scx + 6.8) / grid))
        soc_y0 = int(math.floor((scy - 6.8) / grid))
        soc_y1 = int(math.ceil((scy + 6.8) / grid))
        occ[0, soc_x0:soc_x1 + 1, soc_y0:soc_y1 + 1] = -1
        via_occ[soc_x0:soc_x1 + 1, soc_y0:soc_y1 + 1] = -1

        for pad in soc_fp.Pads():
            nname = pad.GetNetname()
            if not nname or pad.GetNumber() == "49":
                continue
            pnum = int(pad.GetNumber())
            ncode = pad.GetNetCode()
            net_item = pad.GetNet()
            px, py = to_mm(pad.GetPosition().x), to_mm(pad.GetPosition().y)

            side_i = (pnum - 1) // 12
            if side_i == 0:
                out_dir, tan_dir = (-1.0, 0.0), (0.0, 1.0)
                k_signed = (py - scy) / 0.40
            elif side_i == 1:
                out_dir, tan_dir = (0.0, 1.0), (1.0, 0.0)
                k_signed = (px - scx) / 0.40
            elif side_i == 2:
                out_dir, tan_dir = (1.0, 0.0), (0.0, 1.0)
                k_signed = (py - scy) / 0.40
            else:
                out_dir, tan_dir = (0.0, -1.0), (1.0, 0.0)
                k_signed = (px - scx) / 0.40

            depth = 5.5 - abs(k_signed)
            r_turn = 3.70 + depth * 0.36
            r_ring = 7.60
            p_turn = (
                scx + out_dir[0] * r_turn + tan_dir[0] * (k_signed * 0.40),
                scy + out_dir[1] * r_turn + tan_dir[1] * (k_signed * 0.40),
            )
            gx_t = int(round((scx + out_dir[0] * r_ring + tan_dir[0] * (k_signed * 1.20)) / grid))
            gy_t = int(round((scy + out_dir[1] * r_ring + tan_dir[1] * (k_signed * 1.20)) / grid))
            p_ring = (gx_t * grid, gy_t * grid)

            # 0.18 mm for power/GND pins on 1 oz F.Cu (0.60 A -> 7.3 C < 10 C, fits 0.40 mm pitch!)
            sw = 0.18 if nname in high_curr_nets else 0.15
            add_track((px, py), p_turn, 0, net_item, sw)
            add_track(p_turn, p_ring, 0, net_item, sw)
            rasterize_stub_occ(0, (px, py), p_turn, ncode, (gx_t, gy_t))
            rasterize_stub_occ(0, p_turn, p_ring, ncode, (gx_t, gy_t))
            pre_escaped[("U_SOC", pad.GetNumber())] = (0, gx_t, gy_t)
            pre_escaped_codes[(0, gx_t, gy_t)] = ncode
            ox_i, oy_i = int(round(out_dir[0])), int(round(out_dir[1]))
            reserve_runway(0, gx_t, gy_t, ox_i, oy_i, ncode, nname in plane_nets, steps_n=3)

    # ---- Phase 0b: Pre-fanout all fine-pitch ICs (U_DAC, U_HP, U_CHG, J_LCD, J_USB, U_SR1, U_SR2) ----
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        if ref not in ("U_DAC", "U_HP", "U_CHG", "J_LCD", "J_USB", "U_SR1", "U_SR2"):
            continue
        fcx, fcy = fp_centers[ref]
        ly = 0 if fp.GetLayer() == pcbnew.F_Cu else 1
        smd_pads = [
            p for p in fp.Pads()
            if p.GetNetname() and p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD
        ]
        if ref in ("U_DAC", "U_HP", "U_CHG"):
            for side_sign in (-1.0, 1.0):
                spads = [p for p in smd_pads if (to_mm(p.GetPosition().x) - fcx) * side_sign > 0]
                spads.sort(key=lambda p: to_mm(p.GetPosition().y))
                n_p = len(spads)
                for idx, pad in enumerate(spads):
                    px, py = to_mm(pad.GetPosition().x), to_mm(pad.GetPosition().y)
                    ncode = pad.GetNetCode()
                    net_item = pad.GetNet()
                    sw = 0.20 if pad.GetNetname() in high_curr_nets else 0.15
                    k_s = idx - (n_p - 1) / 2.0
                    depth = (n_p - 1) / 2.0 - abs(k_s)
                    tx_turn = px + side_sign * (0.95 + depth * 0.35)
                    gx_t = int(round((px + side_sign * 2.80) / grid))
                    gy_t = int(round((fcy + k_s * 0.80) / grid))
                    p_turn = (tx_turn, py)
                    p_ring = (gx_t * grid, gy_t * grid)
                    add_track((px, py), p_turn, ly, net_item, sw)
                    add_track(p_turn, p_ring, ly, net_item, sw)
                    rasterize_stub_occ(ly, (px, py), p_turn, ncode, (gx_t, gy_t))
                    rasterize_stub_occ(ly, p_turn, p_ring, ncode, (gx_t, gy_t))
                    pre_escaped[(ref, pad.GetNumber())] = (ly, gx_t, gy_t)
                    pre_escaped_codes[(ly, gx_t, gy_t)] = ncode
                    reserve_runway(ly, gx_t, gy_t, int(round(side_sign)), 0, ncode, pad.GetNetname() in plane_nets, steps_n=3)
        elif ref in ("U_SR1", "U_SR2"):
            for side_sign in (-1.0, 1.0):
                spads = [p for p in smd_pads if (to_mm(p.GetPosition().x) - fcx) * side_sign > 0]
                spads.sort(key=lambda p: to_mm(p.GetPosition().y))
                for idx, pad in enumerate(spads):
                    px, py = to_mm(pad.GetPosition().x), to_mm(pad.GetPosition().y)
                    ncode = pad.GetNetCode()
                    net_item = pad.GetNet()
                    sw = 0.20 if pad.GetNetname() in high_curr_nets else 0.15
                    gx_t = int(round((px + side_sign * 1.60) / grid))
                    gy_t = int(round(py / grid))
                    p_ring = (gx_t * grid, gy_t * grid)
                    add_track((px, py), p_ring, ly, net_item, sw)
                    rasterize_stub_occ(ly, (px, py), p_ring, ncode, (gx_t, gy_t))
                    for gy_b in (int(math.floor(py / grid)), int(math.ceil(py / grid))):
                        for gx_s in range(min(int(round(px / grid)), gx_t), max(int(round(px / grid)), gx_t) + 1):
                            if gx_s != gx_t and occ[ly, gx_s, gy_b] == 0:
                                occ[ly, gx_s, gy_b] = -2
                    pre_escaped[(ref, pad.GetNumber())] = (ly, gx_t, gy_t)
                    pre_escaped_codes[(ly, gx_t, gy_t)] = ncode
                    reserve_runway(ly, gx_t, gy_t, int(round(side_sign)), 0, ncode, pad.GetNetname() in plane_nets, steps_n=3)
        elif ref == "J_LCD":
            spads = sorted(smd_pads, key=lambda p: to_mm(p.GetPosition().x))
            n_p = len(spads)
            for idx, pad in enumerate(spads):
                px, py = to_mm(pad.GetPosition().x), to_mm(pad.GetPosition().y)
                ncode = pad.GetNetCode()
                net_item = pad.GetNet()
                sw = 0.20 if pad.GetNetname() in high_curr_nets else 0.15
                k_s = idx - (n_p - 1) / 2.0
                depth = (n_p - 1) / 2.0 - abs(k_s)
                out_y = 1.0 if py >= fcy else -1.0
                ty_turn = py + out_y * (0.95 + depth * 0.32)
                gx_t = int(round((fcx + k_s * 0.80) / grid))
                gy_t = int(round((py + out_y * 3.20) / grid))
                p_turn = (px, ty_turn)
                p_ring = (gx_t * grid, gy_t * grid)
                add_track((px, py), p_turn, ly, net_item, sw)
                add_track(p_turn, p_ring, ly, net_item, sw)
                rasterize_stub_occ(ly, (px, py), p_turn, ncode, (gx_t, gy_t))
                rasterize_stub_occ(ly, p_turn, p_ring, ncode, (gx_t, gy_t))
                pre_escaped[(ref, pad.GetNumber())] = (ly, gx_t, gy_t)
                pre_escaped_codes[(ly, gx_t, gy_t)] = ncode
                reserve_runway(ly, gx_t, gy_t, 0, int(round(out_y)), ncode, pad.GetNetname() in plane_nets)
        elif ref == "J_USB":
            by_xy: Dict[Tuple[float, float], List[pcbnew.PAD]] = {}
            for p in smd_pads:
                key_xy = (round(to_mm(p.GetPosition().x), 2), round(to_mm(p.GetPosition().y), 2))
                by_xy.setdefault(key_xy, []).append(p)
            uniq_groups = sorted(by_xy.items(), key=lambda kv: kv[0][0])
            n_p = len(uniq_groups)
            for idx, ((px, py), pgroup) in enumerate(uniq_groups):
                pad = pgroup[0]
                ncode = pad.GetNetCode()
                net_item = pad.GetNet()
                sw = 0.20 if pad.GetNetname() in high_curr_nets else 0.15
                k_s = idx - (n_p - 1) / 2.0
                depth = (n_p - 1) / 2.0 - abs(k_s)
                ty_turn = py + 0.90 + depth * 0.28
                gx_t = int(round((fcx + k_s * 0.80) / grid))
                gy_t = int(round((py + 3.20) / grid))
                p_turn = (px, ty_turn)
                p_ring = (gx_t * grid, gy_t * grid)
                add_track((px, py), p_turn, ly, net_item, sw)
                add_track(p_turn, p_ring, ly, net_item, sw)
                rasterize_stub_occ(ly, (px, py), p_turn, ncode, (gx_t, gy_t))
                rasterize_stub_occ(ly, p_turn, p_ring, ncode, (gx_t, gy_t))
                for p_same in pgroup:
                    pre_escaped[(ref, p_same.GetNumber())] = (ly, gx_t, gy_t)
                pre_escaped_codes[(ly, gx_t, gy_t)] = ncode
                reserve_runway(ly, gx_t, gy_t, 0, 1, ncode, pad.GetNetname() in plane_nets)

    # Re-assert every pre-escaped anchor cell so neighbor diagonal halos never block an anchor!
    for (ly_a, gx_a, gy_a), ncode_a in pre_escaped_codes.items():
        occ[ly_a, gx_a, gy_a] = ncode_a

    # Direct same-side pad tie bars for adjacent same-net pins (Q_PROT FET_D 5-6-7-8, J_LCD GND 9-10)
    direct_tied_nets: Set[str] = set()
    q_prot_fp = next((fp for fp in board.GetFootprints() if fp.GetReference() == "Q_PROT"), None)
    if q_prot_fp is not None:
        fet_pads = sorted(
            [p for p in q_prot_fp.Pads() if p.GetNetname() == "FET_D"],
            key=lambda p: to_mm(p.GetPosition().y),
        )
        if len(fet_pads) >= 2:
            ni = fet_pads[0].GetNet()
            p0 = (to_mm(fet_pads[0].GetPosition().x), to_mm(fet_pads[0].GetPosition().y))
            p1 = (to_mm(fet_pads[-1].GetPosition().x), to_mm(fet_pads[-1].GetPosition().y))
            add_track(p0, p1, 1, ni, 0.22)
            direct_tied_nets.add("FET_D")

    # ---- Phase 0.5: Connect ALL SMD GND pads straight to In1.Cu FIRST (while board is wide open!) ----
    plane_failed = 0
    for pnet in sorted(plane_nets):
        pads = pad_by_net.get(pnet, [])
        if not pads:
            continue
        net_item = pads[0].GetNet()
        ncode = net_item.GetNetCode()
        gnd_vias: Set[Tuple[int, int]] = set()
        for pad in pads:
            if pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH:
                continue
            ref = pad.GetParentFootprint().GetReference()
            if pad.GetNumber() == "49" and ref == "U_SOC":
                pos = pad.GetPosition()
                gx, gy = int(round(to_mm(pos.x) / grid)), int(round(to_mm(pos.y) / grid))
                place_via(gx, gy, net_item)
                gnd_vias.add((gx, gy))
                continue

            pkey = (ref, pad.GetNumber())
            if pkey in pre_escaped:
                ly, gx, gy = pre_escaped[pkey]
                pts: List[Tuple[float, float]] = []
                if can_use_via_cell_respecting_runways(gx, gy, ncode):
                    place_via(gx, gy, net_item)
                    gnd_vias.add((gx, gy))
                    continue
                cands = [(ly, gx, gy, pts, False)]
            else:
                cands = escape_candidates(pad, ncode, width_mm=0.20, max_cands=8)

            connected_gnd = False
            for ly, gx, gy, pts, v_ok in cands:
                if v_ok and can_use_via_cell_respecting_runways(gx, gy, ncode):
                    for p_a, p_b in zip(pts, pts[1:]):
                        add_track(p_a, p_b, ly, net_item, 0.20)
                        rasterize_stub_occ(ly, p_a, p_b, ncode, (gx, gy))
                    place_via(gx, gy, net_item)
                    gnd_vias.add((gx, gy))
                    connected_gnd = True
                    break
            if connected_gnd:
                continue

            for ly, gx, gy, pts, _ in cands[:4]:
                targets: Set[Tuple[int, int, int]] = set()
                for vx, vy in sorted(gnd_vias):
                    if abs(vx - gx) + abs(vy - gy) <= 35:
                        targets.add((ly, vx, vy))
                for rad in range(1, 25):
                    for dx in range(-rad, rad + 1):
                        for dy in range(-rad, rad + 1):
                            if abs(dx) != rad and abs(dy) != rad:
                                continue
                            vx, vy = gx + dx, gy + dy
                            if can_use_via_cell_respecting_runways(vx, vy, ncode):
                                targets.add((ly, vx, vy))
                    if len(targets) >= 24:
                        break
                path = astar_to_set((ly, gx, gy), targets, ncode, False, max_pop=30000, allowed_layers=(0, 1), respect_runways=True) if targets else None
                if path is not None:
                    for p_a, p_b in zip(pts, pts[1:]):
                        add_track(p_a, p_b, ly, net_item, 0.20)
                        rasterize_stub_occ(ly, p_a, p_b, ncode, (gx, gy))
                    for i in range(len(path) - 1):
                        l0, x0, y0 = path[i]
                        l1, x1, y1 = path[i + 1]
                        if l0 != l1:
                            place_via(x0, y0, net_item)
                            gnd_vias.add((x0, y0))
                        else:
                            add_track((x0 * grid, y0 * grid), (x1 * grid, y1 * grid), l0, net_item, 0.20)
                            occ[l0, x0, y0] = ncode
                            occ[l0, x1, y1] = ncode
                    _, vx_end, vy_end = path[-1]
                    place_via(vx_end, vy_end, net_item)
                    gnd_vias.add((vx_end, vy_end))
                    connected_gnd = True
                    break
            if not connected_gnd:
                plane_failed += 1

    # ---- Phase 1: Rip-Up-and-Reroute across ALL signal & power nets! ----
    # Clear temporary Phase 0.5 runway walls BEFORE snapshotting base_occ so Phase 1 has full routing freedom!
    for (ly_r, rx, ry, nc_r) in temp_runway_occ:
        if occ[ly_r, rx, ry] == nc_r and (ly_r, rx, ry) not in pre_escaped_codes:
            occ[ly_r, rx, ry] = 0
    # Snapshot permanent base state (Phase 0 pre-fanouts + Phase 0.5 GND vias) so rip-ups are 100% exact.
    base_occ = occ.copy()
    base_via_occ = via_occ.copy()
    base_placed_vias = dict(placed_vias)
    base_placed_segs = [list(s) for s in placed_segs]

    signal_nets = [
        n for n in pad_by_net
        if n not in plane_nets and n not in direct_tied_nets and len(pad_by_net[n]) >= 2
    ]
    code_to_name = {pad_by_net[n][0].GetNetCode(): n for n in signal_nets}

    def net_span(nname: str) -> float:
        pts = [(to_mm(p.GetPosition().x), to_mm(p.GetPosition().y)) for p in pad_by_net[nname]]
        return (max(p[0] for p in pts) - min(p[0] for p in pts)) + (max(p[1] for p in pts) - min(p[1] for p in pts))

    def net_priority(n: str) -> int:
        if n in ("USB_DP", "USB_DM", "RF_ANT", "XTAL_IN", "XTAL_OUT", "HP_DETECT", "ADC_BATT"):
            return 0  # High-speed USB differential pair, RF, crystal, and tight edge/divider pins FIRST!
        if n in power_nets and n != "3V3":
            return 1
        if len(pad_by_net[n]) <= 3 and n not in power_nets:
            return 2
        if n == "3V3":
            return 3
        return 4

    signal_nets.sort(key=lambda n: (net_priority(n), net_span(n)))

    # Deferred commit records: {nname: {"ncode", "tracks": [(p1,p2,ly,w)], "vias": [(gx,gy)], "stubs": [(p1,p2,ly,w,end_g)]}}
    routed_data: Dict[str, dict] = {}

    def apply_net_to_grid(data: dict):
        nc = data["ncode"]
        for (p1, p2, ly, w, end_g) in data["stubs"]:
            if end_g is not None:
                occ[ly, end_g[0], end_g[1]] = nc
            placed_segs[ly].append((nc, p1[0], p1[1], p2[0], p2[1], w / 2.0))
            rasterize_stub_occ(ly, p1, p2, nc, end_g)
        for (ly, gx1, gy1, gx2, gy2, w) in data["grid_segs"]:
            mark_segment_occ(ly, gx1, gy1, gx2, gy2, nc, False)
            placed_segs[ly].append((nc, gx1 * grid, gy1 * grid, gx2 * grid, gy2 * grid, w / 2.0))
        for (vgx, vgy) in data["vias"]:
            placed_vias[(vgx, vgy)] = nc
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    ix, iy = vgx + dx, vgy + dy
                    if 0 <= ix < nx and 0 <= iy < ny:
                        via_occ[ix, iy] = nc if (dx == 0 and dy == 0) else -1
            for ly in ALL_LY:
                occ[ly, vgx, vgy] = nc

    def rebuild_grid_from_routed():
        occ[:] = base_occ
        via_occ[:] = base_via_occ
        placed_vias.clear()
        placed_vias.update(base_placed_vias)
        for ly in ALL_LY:
            placed_segs[ly] = list(base_placed_segs[ly])
        for d_net in routed_data.values():
            apply_net_to_grid(d_net)

    def try_route_net(nname: str) -> Tuple[bool, Optional[dict], Set[str]]:
        """Attempt to route `nname` cleanly; on failure return blocking net names for rip-up."""
        pads = pad_by_net[nname]
        net_item = pads[0].GetNet()
        ncode = net_item.GetNetCode()
        is_pwr = nname in power_nets
        width_mm = 0.22 if is_pwr else 0.15
        stub_w = 0.20 if is_pwr else 0.15
        allowed_ly = (0, 1) if is_pwr else ALL_LY

        pad_term_cands: List[List[Tuple[int, int, int, List[Tuple[float, float]]]]] = []
        for pad in pads:
            pkey = (pad.GetParentFootprint().GetReference(), pad.GetNumber())
            if pkey in pre_escaped:
                ly, gx, gy = pre_escaped[pkey]
                pad_term_cands.append([(ly, gx, gy, [])])
            else:
                cands = escape_candidates(pad, ncode, width_mm=stub_w, max_cands=4)
                if not cands:
                    # Identify reroutable blocker nets occupying cells around this pad!
                    pos = pad.GetPosition()
                    pgx, pgy = int(round(to_mm(pos.x) / grid)), int(round(to_mm(pos.y) / grid))
                    ply = 0 if (pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH or pad.IsOnLayer(pcbnew.F_Cu)) else 1
                    reroutable_codes = {routed_data[rn]["ncode"] for rn in routed_data}
                    pad_blockers: Set[str] = set()
                    for rad_b in range(1, 7):
                        for dxb in range(-rad_b, rad_b + 1):
                            for dyb in range(-rad_b, rad_b + 1):
                                ix, iy = pgx + dxb, pgy + dyb
                                if 0 <= ix < nx and 0 <= iy < ny:
                                    cv = int(occ[ply, ix, iy])
                                    if cv in reroutable_codes and cv != ncode:
                                        pad_blockers.add(code_to_name[cv])
                                    vc = placed_vias.get((ix, iy))
                                    if vc in reroutable_codes and vc != ncode:
                                        pad_blockers.add(code_to_name[vc])
                        if pad_blockers:
                            break
                    return False, None, pad_blockers
                pad_term_cands.append([(ly, gx, gy, pts) for ly, gx, gy, pts, _ in cands])

        uniq_pad_cands: List[List[Tuple[int, int, int, List[Tuple[float, float]]]]] = []
        seen_pre: Set[Tuple[int, int, int]] = set()
        for clist in pad_term_cands:
            if len(clist) == 1 and not clist[0][3]:
                key0 = (clist[0][0], clist[0][1], clist[0][2])
                if key0 in seen_pre:
                    continue
                seen_pre.add(key0)
            uniq_pad_cands.append(clist)

        if len(uniq_pad_cands) < 2:
            return True, {"ncode": ncode, "net_item": net_item, "stubs": [], "grid_segs": [], "vias": []}, set()

        data = {"ncode": ncode, "net_item": net_item, "stubs": [], "grid_segs": [], "vias": []}

        # Seed with a via-capable open non-pre-escaped pad if multi-pin
        seed_idx = 0
        if len(uniq_pad_cands) > 2:
            for idx_c, clist in enumerate(uniq_pad_cands):
                if clist[0][3] and can_use_via_cell(clist[0][1], clist[0][2], ncode):
                    seed_idx = idx_c
                    break
            else:
                for idx_c, clist in enumerate(uniq_pad_cands):
                    if clist[0][3]:
                        seed_idx = idx_c
                        break

        seed_ly, seed_gx, seed_gy, seed_pts = uniq_pad_cands[seed_idx][0]
        if seed_pts:
            occ[seed_ly, seed_gx, seed_gy] = ncode
            for p_a, p_b in zip(seed_pts, seed_pts[1:]):
                data["stubs"].append((p_a, p_b, seed_ly, stub_w, (seed_gx, seed_gy)))
                placed_segs[seed_ly].append((ncode, p_a[0], p_a[1], p_b[0], p_b[1], stub_w / 2.0))
                rasterize_stub_occ(seed_ly, p_a, p_b, ncode, (seed_gx, seed_gy))

        net_cells: Set[Tuple[int, int, int]] = {(seed_ly, seed_gx, seed_gy)}
        remaining = [uniq_pad_cands[i] for i in range(len(uniq_pad_cands)) if i != seed_idx]
        deferred: List[List[Tuple[int, int, int, List[Tuple[float, float]]]]] = []
        blockers: Set[str] = set()

        for pass_i in range(2):
            work = remaining if pass_i == 0 else deferred
            if not work:
                break
            while work:
                best_i = 0
                best_d = 10**9
                sample_cells = sorted(net_cells)
                if len(sample_cells) > 40:
                    sample_cells = sample_cells[:: max(1, len(sample_cells) // 40)]
                for idx_r, clist in enumerate(work):
                    _, bx, by, _ = clist[0]
                    for a in sample_cells:
                        d = abs(a[1] - bx) + abs(a[2] - by)
                        if d < best_d:
                            best_d = d
                            best_i = idx_r
                clist = work.pop(best_i)

                routed_term = False
                for c_idx, (ly_b, gx_b, gy_b, pts_b) in enumerate(clist):
                    if pts_b and occ[ly_b, gx_b, gy_b] not in (0, ncode):
                        continue
                    pop_lim = 140000 if c_idx == 0 else 45000
                    path = astar_to_set(
                        (ly_b, gx_b, gy_b), net_cells, ncode, False,
                        max_pop=pop_lim, allowed_layers=allowed_ly, respect_runways=False,
                    )
                    if path is None:
                        continue
                    if pts_b:
                        occ[ly_b, gx_b, gy_b] = ncode
                        for p_a, p_b in zip(pts_b, pts_b[1:]):
                            data["stubs"].append((p_a, p_b, ly_b, stub_w, (gx_b, gy_b)))
                            placed_segs[ly_b].append((ncode, p_a[0], p_a[1], p_b[0], p_b[1], stub_w / 2.0))
                            rasterize_stub_occ(ly_b, p_a, p_b, ncode, (gx_b, gy_b))
                    seg_start = path[0]
                    for node in path:
                        net_cells.add(node)
                    for i in range(len(path) - 1):
                        l0, x0, y0 = path[i]
                        l1, x1, y1 = path[i + 1]
                        if l0 != l1:
                            if (seg_start[1], seg_start[2]) != (x0, y0):
                                data["grid_segs"].append((seg_start[0], seg_start[1], seg_start[2], x0, y0, width_mm))
                                mark_segment_occ(seg_start[0], seg_start[1], seg_start[2], x0, y0, ncode, False)
                                placed_segs[seg_start[0]].append((ncode, seg_start[1] * grid, seg_start[2] * grid, x0 * grid, y0 * grid, width_mm / 2.0))
                            data["vias"].append((x0, y0))
                            placed_vias[(x0, y0)] = ncode
                            for ddx in (-1, 0, 1):
                                for ddy in (-1, 0, 1):
                                    ix, iy = x0 + ddx, y0 + ddy
                                    if 0 <= ix < nx and 0 <= iy < ny:
                                        via_occ[ix, iy] = ncode if (ddx == 0 and ddy == 0) else -1
                            for lly in ALL_LY:
                                occ[lly, x0, y0] = ncode
                            seg_start = path[i + 1]
                        else:
                            if i + 2 < len(path):
                                l2, x2, y2 = path[i + 2]
                                if l2 != l1 or (x2 - x1, y2 - y1) != (x1 - x0, y1 - y0):
                                    data["grid_segs"].append((l0, seg_start[1], seg_start[2], x1, y1, width_mm))
                                    mark_segment_occ(l0, seg_start[1], seg_start[2], x1, y1, ncode, False)
                                    placed_segs[l0].append((ncode, seg_start[1] * grid, seg_start[2] * grid, x1 * grid, y1 * grid, width_mm / 2.0))
                                    seg_start = path[i + 1]
                    lf, xf, yf = path[-1]
                    if (seg_start[1], seg_start[2]) != (xf, yf):
                        data["grid_segs"].append((lf, seg_start[1], seg_start[2], xf, yf, width_mm))
                        mark_segment_occ(lf, seg_start[1], seg_start[2], xf, yf, ncode, False)
                        placed_segs[lf].append((ncode, seg_start[1] * grid, seg_start[2] * grid, xf * grid, yf * grid, width_mm / 2.0))
                    net_cells.add((ly_b, gx_b, gy_b))
                    routed_term = True
                    break

                if not routed_term:
                    if pass_i == 0:
                        deferred.append(clist)
                    else:
                        # Soft-crossing A* to pinpoint exact 1-2 blocking nets for rip-up!
                        reroutable_codes = {routed_data[rn]["ncode"] for rn in routed_data}
                        ly_b, gx_b, gy_b, _ = clist[0]
                        soft_path = astar_to_set(
                            (ly_b, gx_b, gy_b), net_cells, ncode, False,
                            max_pop=120000, allowed_layers=allowed_ly, respect_runways=False,
                            ripup_codes=reroutable_codes,
                        )
                        if soft_path is not None:
                            for idx_sp, (cl_, px_, py_) in enumerate(soft_path):
                                cv = int(occ[cl_, px_, py_])
                                if cv in reroutable_codes and cv != ncode:
                                    blockers.add(code_to_name[cv])
                                for vx_, vy_ in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)):
                                    vc = placed_vias.get((px_ + vx_, py_ + vy_))
                                    if vc in reroutable_codes and vc != ncode:
                                        blockers.add(code_to_name[vc])
                                # If soft_path drops a via here, also collect ALL 4-layer track & 3x3 via blockers!
                                if idx_sp + 1 < len(soft_path) and soft_path[idx_sp + 1][0] != cl_:
                                    for l_all in ALL_LY:
                                        for dx_, dy_ in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)):
                                            if 0 <= px_ + dx_ < nx and 0 <= py_ + dy_ < ny:
                                                cv2 = int(occ[l_all, px_ + dx_, py_ + dy_])
                                                if cv2 in reroutable_codes and cv2 != ncode:
                                                    blockers.add(code_to_name[cv2])
                                    for dx_ in (-1, 0, 1):
                                        for dy_ in (-1, 0, 1):
                                            vc2 = placed_vias.get((px_ + dx_, py_ + dy_))
                                            if vc2 in reroutable_codes and vc2 != ncode:
                                                blockers.add(code_to_name[vc2])
                        return False, None, blockers

        return True, data, set()

    # Main rip-up-and-reroute queue
    queue: List[str] = list(signal_nets)
    rip_counts: Dict[str, int] = {n: 0 for n in signal_nets}
    max_total_rips = 900
    total_rips = 0
    failed_nets_set: Set[str] = set()

    while queue:
        nname = queue.pop(0)
        if nname in routed_data:
            continue
        ok, data, blockers = try_route_net(nname)
        if ok and data is not None:
            routed_data[nname] = data
            failed_nets_set.discard(nname)
            continue

        # Partial state from failed attempt must be rolled back cleanly!
        rebuild_grid_from_routed()

        if blockers and total_rips < max_total_rips and rip_counts[nname] < 28:
            # Rip up blocking nets (deterministic tie-break on net name, max 4 blockers at once)
            rip_list = sorted(blockers, key=lambda bn: (rip_counts.get(bn, 0), len(pad_by_net[bn]), bn))[:4]
            ripped_any = False
            for bn in rip_list:
                if bn in routed_data and rip_counts[bn] < 28:
                    del routed_data[bn]
                    rip_counts[bn] += 1
                    total_rips += 1
                    ripped_any = True
            if ripped_any:
                rebuild_grid_from_routed()
                rip_counts[nname] += 1
                # Route the previously blocked net FIRST; keep outer-only power nets near front, push signal blockers to back!
                pwr_back = [bn for bn in rip_list if bn in power_nets and bn not in routed_data and bn not in queue]
                sig_back = [bn for bn in rip_list if bn not in power_nets and bn not in routed_data and bn not in queue]
                queue = [nname] + pwr_back + queue + sig_back
                continue

        failed_nets_set.add(nname)

    # Emit ALL cleanly routed Phase 1 tracks & vias to the KiCad board!
    for nname, data in routed_data.items():
        ni = data["net_item"]
        for (p1, p2, ly, w, _end_g) in data["stubs"]:
            add_track(p1, p2, ly, ni, w)
        for (ly, gx1, gy1, gx2, gy2, w) in data["grid_segs"]:
            add_track((gx1 * grid, gy1 * grid), (gx2 * grid, gy2 * grid), ly, ni, w)
        seen_v: Set[Tuple[int, int]] = set()
        for (vgx, vgy) in data["vias"]:
            if (vgx, vgy) not in seen_v and (vgx, vgy) not in base_placed_vias:
                seen_v.add((vgx, vgy))
                v = pcbnew.PCB_VIA(board)
                v.SetPosition(pcbnew.VECTOR2I(mm(vgx * grid), mm(vgy * grid)))
                v.SetDrill(mm(0.25))
                v.SetWidth(mm(0.45))
                v.SetViaType(pcbnew.VIATYPE_THROUGH)
                v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
                v.SetNet(ni)
                board.Add(v)

    routed_nets = len(direct_tied_nets) + len(routed_data)
    failed_nets = sorted(failed_nets_set)

    return {
        "routed_signal_nets": routed_nets,
        "total_signal_nets": len(signal_nets),
        "plane_failed": plane_failed,
        "total_rips": total_rips,
        "failed_nets": failed_nets,
    }


def _write_schematic(
    sch_path: str,
    parts: list,
    nets: Dict[str, Dict[str, str]],
    no_connect: Dict[str, Tuple[str, ...]],
    power_flags: Tuple[str, ...],
):
    """Write a KiCad 9.0.9 .kicad_sch with 100% parity to the generated PCB."""
    K = W.K
    project = "openfm1"
    root_uuid = W.uid(f"{project}:sheet:root")

    lib_symbols: Dict[str, list] = {}
    items: list = []

    def get_sym(lib_id: str) -> list:
        if lib_id not in lib_symbols:
            lib, name = lib_id.split(":")
            lib_symbols[lib_id] = W.library_symbol(SYMBOLS, lib, name)
        return lib_symbols[lib_id]

    grid = 2.54

    def snap(v: float) -> float:
        return round(v / grid) * grid

    x_cur, y_cur = 25.4, 25.4
    row_h = 0.0
    row_max_x = 1050.0

    for ref, val, sym_id, fp_id, _xy, _rot, _side in parts:
        lsym = get_sym(sym_id)
        upins = W.unit_pins(lsym)
        ref_nets = nets.get(ref, {})
        all_pins = sorted({pn for pdict in upins.values() for pn in pdict.keys()})

        for unit in sorted(upins.keys()):
            pins_u = upins[unit]
            xs = [p[0] for p in pins_u.values()] or [0.0]
            ys = [p[1] for p in pins_u.values()] or [0.0]
            w_sym = max(xs) - min(xs) + 30.48
            h_sym = max(ys) - min(ys) + 20.32
            if x_cur + w_sym > row_max_x:
                x_cur = 25.4
                y_cur = snap(y_cur + row_h + 15.24)
                row_h = 0.0

            cx = snap(x_cur - min(xs) + 15.24)
            cy = snap(y_cur + max(ys) + 10.16)
            row_h = max(row_h, h_sym)
            x_cur = snap(x_cur + w_sym + 10.16)

            items.append(
                W.placed(
                    sym_id, ref, val, fp_id, cx, cy,
                    pin_numbers=all_pins,
                    key=f"{project}:{ref}:u{unit}",
                    project=project,
                    root_uuid=root_uuid,
                    unit=unit,
                )
            )
            mid_x = (min(xs) + max(xs)) / 2.0
            for pnum, (px, py) in pins_u.items():
                gx = round(cx + px, 4)
                gy = round(cy - py, 4)
                if pnum in ref_nets:
                    left = px < mid_x
                    items.append(W.global_label(ref_nets[pnum], gx, gy, left=left))
                else:
                    items.append(W.no_connect(gx, gy, f"{ref}:{unit}:{pnum}"))

    pwr_sym = get_sym("power:PWR_FLAG")
    pwr_pins = W.pins(pwr_sym)
    pf_x = 25.4
    pf_y = snap(y_cur + row_h + 25.4)
    for idx, pnet in enumerate(power_flags):
        cx = snap(pf_x + idx * 35.56)
        cy = pf_y
        items.append(
            W.placed(
                "power:PWR_FLAG", f"#FLG0{idx + 1}", "PWR_FLAG", "", cx, cy,
                pin_numbers=list(pwr_pins.keys()),
                key=f"{project}:pwrflag:{pnet}",
                project=project,
                root_uuid=root_uuid,
                in_bom=False,
                unit=1,
            )
        )
        px, py = pwr_pins["1"]
        items.append(W.global_label(pnet, round(cx + px, 4), round(cy - py, 4), left=False))

    doc = W.sheet(root_uuid, list(lib_symbols.values()), items, paper="A0")
    with open(sch_path, "w", encoding="utf-8") as fh:
        fh.write(K.dump(doc))


def _write_land_drawing(fp: pcbnew.FOOTPRINT, out_path: str, title: str, source: str):
    to_mm = pcbnew.ToMM
    pads_out = []
    pos = fp.GetPosition()
    cx, cy = to_mm(pos.x), to_mm(pos.y)
    for pad in fp.Pads():
        if not pad.GetNumber():
            continue
        ppos = pad.GetPosition()
        sz = pad.GetSize()
        pads_out.append({
            "number": pad.GetNumber(),
            "function": pad.GetPinFunction() or pad.GetNumber(),
            "x": round(to_mm(ppos.x) - cx, 4),
            "y": round(to_mm(ppos.y) - cy, 4),
            "w": round(to_mm(sz.x), 4),
            "h": round(to_mm(sz.y), 4),
        })
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(
            {"part": title, "source": source, "view": "top", "y_axis": "down", "pads": pads_out},
            fh,
            indent=2,
        )


def build_pcb(out_dir: str, cfg: OpenFM1Config = CONFIG) -> dict:
    """Generate routed 6-layer KiCad 9.0.9 PCB, matching schematic, land drawings, and JLCPCB CPL."""
    import hashlib

    pcb_dir = os.path.join(str(out_dir), "pcb")
    os.makedirs(pcb_dir, exist_ok=True)
    pcb_path = os.path.join(pcb_dir, "openfm1.kicad_pcb")
    sch_path = os.path.join(pcb_dir, "openfm1.kicad_sch")
    stamp_path = os.path.join(pcb_dir, ".pcb_build_stamp.json")

    h = hashlib.sha256()
    h.update(repr(cfg).encode("utf-8"))
    for src_f in (os.path.abspath(__file__), os.path.join(os.path.dirname(os.path.abspath(__file__)), "openfm1_spec.py")):
        if os.path.isfile(src_f):
            h.update(open(src_f, "rb").read())
    sig = h.hexdigest()
    if os.path.isfile(stamp_path) and os.path.isfile(pcb_path) and os.path.isfile(sch_path):
        try:
            cached = json.load(open(stamp_path, encoding="utf-8"))
            if cached.get("sig") == sig:
                return cached["result"]
        except Exception:
            pass

    parts, nets, no_connect, power_flags, keepout_rect = _build_parts_and_nets(cfg)

    mm = pcbnew.FromMM
    board = pcbnew.BOARD()
    board.SetCopperLayerCount(6)

    ds = board.GetDesignSettings()
    ds.m_TrackMinWidth = mm(0.15)
    ds.m_ViasMinSize = mm(0.40)
    ds.m_ViasMinDrill = mm(0.20)
    ds.m_MinClearance = mm(0.15)
    ds.m_CopperEdgeClearance = mm(0.35)

    net_items: Dict[str, pcbnew.NETINFO_ITEM] = {}
    all_net_names = sorted({n for m in nets.values() for n in m.values()})
    for nname in all_net_names:
        ni = pcbnew.NETINFO_ITEM(board, nname)
        board.Add(ni)
        net_items[nname] = ni

    sym_pin_cache: Dict[str, Dict[str, Tuple[str, str]]] = {}

    def get_sym_pins(sym_id: str) -> Dict[str, Tuple[str, str]]:
        if sym_id not in sym_pin_cache:
            lib, name = sym_id.split(":")
            lsym = W.library_symbol(SYMBOLS, lib, name)
            mp: Dict[str, Tuple[str, str]] = {}

            def walk(node):
                for item in node:
                    if isinstance(item, list):
                        if W.K.head(item) == "pin":
                            mp.setdefault(
                                str(W.K.value(item, "number")),
                                (str(W.K.value(item, "name")), str(item[1])),
                            )
                        walk(item)

            walk(lsym)
            sym_pin_cache[sym_id] = mp
        return sym_pin_cache[sym_id]

    fp_by_ref: Dict[str, pcbnew.FOOTPRINT] = {}
    for ref, val, sym_id, fp_id, (x, y), rot, side in parts:
        flib, fpname = fp_id.split(":")
        fp = pcbnew.FootprintLoad(os.path.join(FOOTPRINTS, flib + ".pretty"), fpname)
        fp.SetFPID(pcbnew.LIB_ID(flib, fpname))
        fp.SetReference(ref)
        fp.SetValue(val)
        fp.SetPosition(pcbnew.VECTOR2I(mm(x), mm(y)))
        if rot:
            fp.SetOrientationDegrees(rot)
        # Keep stock footprint graphics intact so lib_footprint_mismatch = 0!
        fp.Reference().SetVisible(False)
        fp.Value().SetVisible(False)

        sp = get_sym_pins(sym_id)
        rmap = nets.get(ref, {})
        for pad in fp.Pads():
            num = pad.GetNumber()
            if num in rmap:
                pad.SetNet(net_items[rmap[num]])
            if num in sp:
                pad.SetPinFunction(sp[num][0])
                pad.SetPinType(sp[num][1])
        board.Add(fp)
        if side == "B.Cu":
            fp.Flip(fp.GetPosition(), False)
        fp_by_ref[ref] = fp

    # Board outline (Edge.Cuts)
    outline = [(0.0, 0.0), (cfg.pcb_w_mm, 0.0), (cfg.pcb_w_mm, cfg.pcb_h_mm), (0.0, cfg.pcb_h_mm)]
    for a, b in zip(outline, outline[1:] + outline[:1]):
        e = pcbnew.PCB_SHAPE(board)
        e.SetShape(pcbnew.SHAPE_T_SEGMENT)
        e.SetStart(pcbnew.VECTOR2I(mm(a[0]), mm(a[1])))
        e.SetEnd(pcbnew.VECTOR2I(mm(b[0]), mm(b[1])))
        e.SetLayer(pcbnew.Edge_Cuts)
        e.SetWidth(mm(0.15))
        board.Add(e)

    # 6 concentric M2 clearance mounting holes (Ø2.4 mm NPTH cutouts on Edge.Cuts)
    # + clean F.SilkS / B.SilkS mounting rings (clear of all pads & tracks by >= 1.7 mm)
    for bx, by in SCREW_BOSSES_XY:
        kx, ky = device_to_pcb_xy(bx, by, cfg)
        hole = pcbnew.PCB_SHAPE(board)
        hole.SetShape(pcbnew.SHAPE_T_CIRCLE)
        hole.SetCenter(pcbnew.VECTOR2I(mm(kx), mm(ky)))
        hole.SetEnd(pcbnew.VECTOR2I(mm(kx + cfg.screw_hole_r_mm), mm(ky)))
        hole.SetLayer(pcbnew.Edge_Cuts)
        hole.SetWidth(mm(0.15))
        board.Add(hole)
        for silk_ly in (pcbnew.F_SilkS, pcbnew.B_SilkS):
            ring = pcbnew.PCB_SHAPE(board)
            ring.SetShape(pcbnew.SHAPE_T_CIRCLE)
            ring.SetCenter(pcbnew.VECTOR2I(mm(kx), mm(ky)))
            ring.SetEnd(pcbnew.VECTOR2I(mm(kx + cfg.screw_hole_r_mm + 0.45), mm(ky)))
            ring.SetLayer(silk_ly)
            ring.SetWidth(mm(0.15))
            board.Add(ring)

    # All-layer RF Antenna Keep-Out Rule Area (RF_ANT_KEEPOUT)
    kx0, ky0, kx1, ky1 = keepout_rect
    kz = pcbnew.ZONE(board)
    kz.SetZoneName("RF_ANT_KEEPOUT")
    kz.SetIsRuleArea(True)
    kz.SetDoNotAllowCopperPour(True)
    kz.SetDoNotAllowTracks(True)
    kz.SetDoNotAllowVias(True)
    kz.SetDoNotAllowPads(True)
    kz.SetDoNotAllowFootprints(False)
    lset = pcbnew.LSET()
    for ly in (pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.In3_Cu, pcbnew.In4_Cu, pcbnew.B_Cu):
        lset.AddLayer(ly)
    kz.SetLayerSet(lset)
    kpoly = kz.Outline()
    kpoly.NewOutline()
    for px, py in ((kx0, ky0), (kx1, ky0), (kx1, ky1), (kx0, ky1)):
        kpoly.Append(mm(px), mm(py))
    board.Add(kz)

    # Solid inner planes: In1.Cu = GND, In4.Cu = 3V3 (In2.Cu & In3.Cu are orthogonal signal highways!)
    for zlayer, znet in ((pcbnew.In1_Cu, "GND"), (pcbnew.In4_Cu, "3V3")):
        z = pcbnew.ZONE(board)
        z.SetLayer(zlayer)
        z.SetNet(net_items[znet])
        z.SetMinThickness(mm(0.20))
        z.SetLocalClearance(mm(0.20))
        z.SetThermalReliefGap(mm(0.25))
        z.SetThermalReliefSpokeWidth(mm(0.30))
        zpoly = z.Outline()
        zpoly.NewOutline()
        m = 1.0
        for px, py in ((m, m), (cfg.pcb_w_mm - m, m), (cfg.pcb_w_mm - m, cfg.pcb_h_mm - m), (m, cfg.pcb_h_mm - m)):
            zpoly.Append(mm(px), mm(py))
        board.Add(z)

    route_stats = _route_board(board, cfg, keepout_rect)

    # Save, reload for full board context, fill inner planes, and save
    pcbnew.SaveBoard(pcb_path, board)
    board = pcbnew.LoadBoard(pcb_path)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    pcbnew.SaveBoard(pcb_path, board)

    # Write project file AFTER final SaveBoard with JLCPCB 4-layer 0.15 mm default netclass clearance
    pro_path = pcb_path[:-len(".kicad_pcb")] + ".kicad_pro"
    if os.path.exists(pro_path):
        with open(pro_path, encoding="utf-8") as fh:
            pro = json.load(fh)
    else:
        pro = {}
    pro.setdefault("net_settings", {}).setdefault("classes", [{}])[0].update({
        "name": "Default",
        "clearance": 0.15,
        "track_width": 0.15,
        "via_diameter": 0.45,
        "via_drill": 0.25,
    })
    pro.setdefault("board", {}).setdefault("design_settings", {}).setdefault("rules", {}).update({
        "min_via_diameter": 0.40,
        "min_through_hole_diameter": 0.20,
    })
    with open(pro_path, "w", encoding="utf-8") as fh:
        json.dump(pro, fh, indent=2)
    for ext in (".kicad_prl",):
        side = pcb_path[:-len(".kicad_pcb")] + ext
        if os.path.exists(side):
            os.remove(side)

    _write_schematic(sch_path, parts, nets, no_connect, power_flags)

    soc_land_rel = os.path.join("build", "pcb", "ac7911ba_qfn48_land.json")
    dac_land_rel = os.path.join("build", "pcb", "cs4344_msop10_land.json")
    _write_land_drawing(
        fp_by_ref["U_SOC"], os.path.join(pcb_dir, "ac7911ba_qfn48_land.json"),
        "AC7911BA QFN-48-1EP 6x6mm P0.4mm",
        "JEDEC MO-220 / JieLi AC7911B QFN-48 6x6mm 0.4mm pitch land pattern (LCSC C42389637)",
    )
    _write_land_drawing(
        fp_by_ref["U_DAC"], os.path.join(pcb_dir, "cs4344_msop10_land.json"),
        "Cirrus Logic CS4344 MSOP-10 3x3mm P0.5mm",
        "Cirrus Logic CS4344 datasheet DS613F5 10-pin MSOP land pattern",
    )

    cpl_path = os.path.join(pcb_dir, "jlcpcb_cpl.csv")
    with open(cpl_path, "w", encoding="utf-8") as fh:
        fh.write("Designator,Mid X,Mid Y,Layer,Rotation\n")
        for ref, _val, _sym, _fp, (x, y), rot, side in parts:
            layer_str = "top" if side == "F.Cu" else "bottom"
            fh.write(f"{ref},{x:.3f}mm,{cfg.pcb_h_mm - y:.3f}mm,{layer_str},{rot:.1f}\n")

    result = {
        "pcb_board": os.path.join("build", "pcb", "openfm1.kicad_pcb"),
        "pcb_schematic": os.path.join("build", "pcb", "openfm1.kicad_sch"),
        "cpl_csv": os.path.join("build", "pcb", "jlcpcb_cpl.csv"),
        "land_drawings": {"U_SOC": soc_land_rel, "U_DAC": dac_land_rel},
        "part_count": len(parts),
        "net_count": len(all_net_names),
        "route_stats": route_stats,
    }
    with open(stamp_path, "w", encoding="utf-8") as fh:
        json.dump({"sig": sig, "result": result}, fh, indent=2)
    return result
