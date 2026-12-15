---
as_of: b0aac77fa36d017f
---

1. Order a 5-board JLCPCB 6-layer ENIG SMT PCBA prototype batch using `build/pcb/openfm1.kicad_pcb` and `build/pcb/jlcpcb_cpl.csv` ($83.09/unit rolled-up BOM).
2. Print `build/print/top_shell_petg.stl`, `bottom_shell_petg.stl`, `knobs_petg.stl` (PETG) and `keymat_tpu95a.stl` (95A TPU) support-free on a 0.4 mm nozzle printer (or slice `build/print/openfm1_multimaterial.3mf`).
3. Assemble with the Amazon-sourced 1.54-inch ST7789 TFT, 2000 mAh 3-pin JST-PH LiPo, 28 mm speaker, 7 EC11E encoders, 1 CA9-V10 pot, and M2x14 stainless button-head screws with M2 brass heat-set inserts.
4. Flash `m-bootloader`, `m-vave/fm1_open`, and `Felucca` over USB-C and record measured hardware results via `nopekit interview draft|confirm` to settle C15 and calibrate `fm1.netlist_parity`.
