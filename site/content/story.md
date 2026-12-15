---
as_of: 83c2fd7607916a32
---

# Building an Open-Source M-VAVE FM-1

The M-VAVE FM-1 pocket synthesizer sparked a wave of open-source firmwares (`m-vave/fm1_open`, `Felucca`, `Fune`, `m-bootloader`) for its JieLi AC7911BA SoC. OpenFM-1 turns community teardown and BSP docs into an open, 3D-printable, serviceable hardware design at $83.09/unit in a 5-unit batch (below the $100 budget).

## Key Engineering Choices

- **True binary compatibility:** OpenFM-1 uses the stocked JieLi AC7911BA QFN-48 (LCSC `C42389637`, 1 MiB internal SiP flash) wired pin-for-pin to `felucca-bsp/boards/fm1/`. The 2x74HC595 11x6 matrix, `PA2` shared `/OE` + backlight tie, ST7789 SPI1 display, CS4344 I2S DAC, and TRS MIDI-In pass with 0 mismatches (`fm1.netlist_parity`).
- **Minimal builder soldering:** JLCPCB 6-layer ENIG SMT PCBA pre-assembles all 41 soft-touch EVQP2 SMD switches, 56 diodes, 42 LEDs, SoC, DAC, amps, charger, protector, fast fuse, and USB-C port (0 DRC, 0 ERC, 0 unconnected). Builders plug in the Amazon-sourced ST7789 TFT, 2000 mAh 3-pin JST-PH LiPo, and 28 mm speaker.
- **Support-free PETG + TPU 95A printability:** Rigid PETG shells print support-free with 2.0 mm walls (0.00% overhang past 45 deg). The 27 chromatic keys and 14 buttons print as one compliant TPU 95A keymat (1.0 mm membrane, 0.45 mm radial clearance).
- **MakerWorld fit and thermal margin:** The 161.5 x 96.5 x 28.5 mm pocket silhouette fits existing MakerWorld FM-1 stands, covers, and knob caps. Worst-case sealed skin temperature stays at 33.81 C (<= 42 C limit).
