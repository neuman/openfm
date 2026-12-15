---
as_of: ec0afd4616a9247e
---

# KiCad 9 Mainboard & FM-1 Binary Compatibility

The 6-layer JLCPCB-standard ENIG mainboard (`153.5 x 88.5 mm`, 1.6 mm FR4, solid `In1.Cu` GND and `In4.Cu` 3V3 planes, 203 components) passes KiCad 9.0.9 DRC, ERC, schematic parity, and zero unconnected nets. It also passes all 13 JLCPCB fab rules, land-pattern fits (`U_SOC` 0.000/0.100 mm, `U_DAC` 0.000/0.175 mm), 6-layer RF antenna keep-out, and IPC-2221 heating (`7.3 C <= 10 C`).

Every AC7911BA GPIO, 2x74HC595 column, `PA2` shared `/OE` + backlight tie, 41 switches, 7 encoders, and 42 LEDs matches `felucca-bsp/boards/fm1/` with 0 mismatches (`fm1.netlist_parity`). ST7789 SPI1, CS4344 I2S, TRS MIDI-In, USB-C `CC1`/`CC2` termination, and all 3 power connector matings (`J_BATT`, `J_USB`, `J_LCD`) pass with 0 hazards.

![OpenFM-1 Top Copper & Silkscreen](img/pcb_top.svg)

![OpenFM-1 Bottom Copper & Silkscreen](img/pcb_bottom.svg)
