---
as_of: 84f1e8c0bbcf002c
---

# Small-Batch Sourcing & Physical Bring-Up

Every non-PCBA part (ST7789 IPS TFT, 2000 mAh 3-pin JST-PH LiPo, 28 mm 8 Ohm speaker, 7 Alps EC11E encoders, 1 ACP CA9-V10 vertical pot, and M2x14 button-head screws + M2 brass heat-set inserts) is stocked on Amazon and standard distributors. At quantity 5, the complete rolled-up BOM (JLCPCB 6-layer ENIG SMT PCBA plus peripherals, excluding filament) totals **$83.09/unit** (`$415.45` for 5 units, `$3.50` MOQ idle capital, `<= 4 wk` lead time), staying `$16.91/unit` under the `$100` budget.

End-to-end physical bring-up (flashing unmodified `m-vave/fm1_open` and `Felucca` on real AC7911BA silicon, verifying audio/MIDI/BLE, confirming TPU 95A key feel, and checking MakerWorld stand fit) stays pending physical build (`C15`) until the first prototype is assembled and sealed via `nopekit interview draft|confirm`.
