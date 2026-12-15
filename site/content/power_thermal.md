---
as_of: f6037a4eae3bbe00
---

# LiPo Safety & Handheld Thermals

A standard plug-in 3-pin JST-PH 3.7 V 2000 mAh DTP704060 LiPo pouch powers OpenFM-1 with 1.3 mm vertical swelling clearance under the mainboard. Charging is governed by a Microchip MCP73833 linear charger (`R_PROG = 2.4 kOhm` 1%, holding `4.232 V <= 4.25 V` and `0.463 A <= 2.0 A`, inside USB 2.0 default 500 mA) with hardware `5.34..43.47 C` JEITA temperature cutoff inside `0..45 C` via a 10 kOhm B4250 NTC thermistor.

An AP9101CK + FDS6890A 1S protector cuts off over-discharge at `2.85 V >= 2.50 V`, and a fast-acting Bourns `SF-1206F075` 0.75 A SMD fuse protects the `VSYS` bus (`50 A / 35 A` interrupt ratio `1.43x`, overload ratio `1.17x`, and `1 ms` trip vs `10.4 ms` adiabatic copper limit at 8 A = `10.4x`). Under worst-case simultaneous charging and full load (`2.133 W` in `charge-in-use`), the sealed PETG shell average skin temperature reaches `33.81 C <= 42.0 C` at 25 C ambient.
