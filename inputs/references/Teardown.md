---
title: "Teardown"
parent: Hardware
nav_order: 1.5
---

# Teardown

How to open an FM-1, and what the board shows. The photos are of one unit, opened on 2026-11-28; its board stamp
reads July 2026 (below) and its flash reports the Puya ID `856014`. A second unit (August 2026, also Puya) is
compared [below](#a-second-unit). Everything read off the photos is **[HW]**; what a part *does* is often a guess from where it
sits, and is marked **[?]**. Other units, especially newer ones, may differ: photos of them are welcome
([Contributing](Contributing.md)).

![The FM-1 from the front](img/teardown/front.jpg)

## Opening it

- **Six screws** hold the back panel, not five: the sixth is in the middle, **under the sticker** on the back. Peel
  or pierce the sticker to reach it. The other five are at the corners and edges.
- With the screws out, the back panel is still held by **plastic clips** along its bottom edge (the edge nearest the
  keys) and at the two lower corners.
- The **speaker** sits in the back panel in a twist-lock holder and stays wired to the board: lift the panel gently,
  then unplug its two-pin connector (J13) if needed. The plug has a latch: push down the small tab on top, then pull
  (Nicolas Ayastuy, video, 1:47).
- The **screen's flex cable** (J12, on the front) has a flip-up locking tab, and it can lift when the board comes out:
  check it before closing (same video, 2:27).
- With the back panel off, the battery, the speaker connector and the back of the board are in reach.
- The **keypad** is one rubber sheet with carbon-coated contacts on its underside, pressing on the board's pads like a
  TV remote's; it sits loose against the front, with no screws. The buttons and OCT keys are ordinary tactile
  switches (same video, 3:07–4:47).
- **Mind the power switch.** Two owners broke the switch's lever while taking the unit apart (JesusDoesVegas and
  CrystalSplice, r/MVaveFM1, 2026-11-28): it "breaks off very easily". The switch's part is not identified; a
  replacement that fits is being looked for.

![Inside of the back panel: six screw posts, the speaker in its holder, clips along the bottom edge](img/teardown/back-panel.jpg)

## The board

The main board is silkscreened **`DX7 MB V07`**, with `260708` beside it (hidden by an encoder on this unit, readable on the
[second](#a-second-unit); perhaps a design date, 2026-07-08). The back carries a printed stamp **`MA 26 07 10`**, likely the production date (2026-07-10), matching
the battery's own date (2026-07-09).

![Front of the main board, labelled: encoders, MASTER pot, SoC, wire antenna, U2 and U3 (74HC595), U4 (speaker amplifier), buttons, key pads, board name](img/teardown/board-front-labelled.jpg)

*Front of the main board. [Unlabelled photo](img/teardown/board-front.jpg).*

### Front side

| Part | Marking or label | Notes | Tag |
| --- | --- | --- | --- |
| SoC | JL logo, `C188612-11B8` (some digits hard to read) | 48 contacts, 12 a side, showing past the body's edge on all four sides. **Most likely a QFN-48**: first read here as LQFP leads, but two commenters say it is a QFN and what shows past the edge is solder on the pads, not legs (jvonnieda; jnftech: "most certainly a QFN"). They stick out about 0.5 mm, half of an LQFP-48's usual 1 mm, which fits. This also matches the resource hub's QFN-48, against FM-1-RE's LQFP48. See [Open Questions](Open-Questions.md#hardware) (Q11). | [HW] [?] |
| Crystal | `24.000 MHz` | beside the SoC; the clock the audio rate derives from ([Audio Output](Audio-Output.md)) | [HW] |
| Antenna | a **red wire** soldered to pad P1, labelled 天线 ("antenna") | the 2.4 GHz antenna is a length of wire lying over the board ([Bluetooth and WiFi](Bluetooth-and-WiFi.md)). There is **no separate radio chip**: Bluetooth and WiFi are in the SoC.  On another unit the wire's feed runs from a SoC pin through a capacitor to C48 and the pad; the video takes the wire for a repair, but it is the antenna (video, 18:06). [?] for the path.| [HW] |
| Shield | an outline around the SoC with slots | footprint for a shield can; none is fitted | [HW] |
| Optocoupler | `OCIC P2362 2819`, white SMD package, six pads | next to the 3.5 mm jack beside the USB-C port. Likely a TLP2362-type logic-output photocoupler. It is the **MIDI-in** stage: only an input needs one, since the sending device lights its LED and the two sides share no ground (irregularshed, r/MVaveFM1). | [HW] |
| U5 | no readable marking, even under a microscope: there is faint writing, but it couldn't be read (Nicolas Ayastuy, video, 13:40–16:09) | small 16-contact package beside the jacks, also a QFN (jnftech, r/MVaveFM1), behind ferrites FB84 and FB85. Likely the **analog output stage**: the DAC (U9) can't drive headphones itself, so U5 probably amplifies for the headphone jack and may also feed a mono mix to the speaker amplifier (CrystalSplice, r/MVaveFM1, a reasoned guess; the part is still unidentified). One owner whose line/headphone output is dead while USB audio and the speaker work found under 10 mV peak to peak on the output and **U5 running hot** (robjasey, r/MVaveFM1, 2026-11-28), which points to U5 being in the headphone path. | [HW] [?] |
| U9 | `344C` / `LYF1` (read the same under a microscope, video 13:26) | MSOP-10 beside U5. A **Cirrus Logic CS4344**, a 24-bit stereo audio DAC up to 192 kHz, fed by the SoC over I2S (CrystalSplice, r/MVaveFM1). It fits: the CS4344 is a 10-pin part, `344C` reads as the end of its name, and its four inputs (master clock, bit clock, word clock, data) match the four lines the firmwares drive, PC0 MCLK, PC1 BCLK, PC2 LRCK, PC6 data ([Audio Output](Audio-Output.md)). The top marking is not checked against Cirrus's datasheet. | [HW] [?] |
| U6 | logo, `CHYu` | SOT-23-6 | [HW] [?] |
| U4 | `SL5316D` / `6252KD`; `SL5316D` / `6306KD` on another unit (video, 12:57), so the second line is a date or lot code | 10-lead SOP below the jacks: the **speaker amplifier**, an SL5316D made by ChipSourceTek, "surprisingly decent" and able to drive a better speaker than the stock one (CrystalSplice, r/MVaveFM1). A supplier listing describes an "SL5316" as an audio power amplifier with a built-in boost and automatic gain control. No maker's datasheet found. | [HW] [?] |
| U2, U3 | no marking readable in the photos | two SOP-16s side by side below the SoC: the **74HC595** shift registers the code drives ([Controls](Controls.md)), readable "with sufficient magnification" (CrystalSplice, r/MVaveFM1) | [HW] |
| L1, L2 | `4R7`, `100` | 4.7 µH and 10 µH power inductors (L2 beside the SoC) | [HW] |
| C98, C99, C100, C102 | — | just right of the SoC. These are the capacitors the hub's TNFM mod cuts "to disconnect the internal DAC" ([Audio Output](Audio-Output.md)); their place, next to the chip, fits that. | [HW] [?] |
| J12 | FPC connector | the screen's flex cable | [HW] |
| J6 | slide switch | the power switch; LED2, a two-colour LED, next to it | [HW] |
| Encoders and pot | E2–E5 (KNOB1–4), E6 and two more; RW1 | **7 encoders** and one pot, MASTER (RW1, the knob with the pointer) | [HW] |
| Buttons | K30–K41, plus two for OCT | **14 tactile switches**, each with its own LED | [HW] |
| Keys | 27 interdigitated pads, each with an LED in the middle | 11 in the upper row, 16 in the lower; the rubber key presses on the pads | [HW] |
| Diodes | D1–D57, glass MELF | one beside each key, button and encoder: the diode matrix ([Controls](Controls.md)) | [HW] |
| Through-hole pads | unlabelled | a column of four beside U4, two more above it: six in all, likely the **leads of the three electrolytic capacitors** (C111–C113) on the back, which sit at the mirrored spot (Cultural-Ad7133, r/MVaveFM1). Not test pads, then. Three more pads near Q3 are unexplained. | [HW] [?] |

There is **no 8-pin flash chip** on the front, and no SOIC-8 anywhere near the SoC: that fits the flash being inside
the SoC's package ([Flash Storage](Flash-Storage.md); Q12).

![Detail, labelled: SoC, crystal, wire antenna, optocoupler, U4 (SL5316D speaker amplifier), U5 (likely headphone amplifier), U6, U9 (CS4344 DAC), C98-C102, capacitor leads, jacks, USB-C, power switch](img/teardown/board-detail-labelled.jpg)

*Around the SoC. Labels marked "likely" are not settled; see the tables. [Unlabelled photo](img/teardown/board-detail.jpg).*

### Back side

| Part | Marking or label | Notes | Tag |
| --- | --- | --- | --- |
| Battery | `DTP704060 3.7V 2000mAh 7.4Wh`, dated `2026 07 09` | Li-polymer pouch, taped to the board. One owner says a cell of up to about 5,000 mAh fits if you find the right size, with a longer charge time (r/MVaveFM1, 2026-11-28); not checked here.  The case has room for a bigger cell if the middle screw (the one under the sticker) is left out, since the clips hold the panel; keep a three-wire battery, as the third wire is the thermistor and a charger may refuse a battery without it (Nicolas Ayastuy, video, 6:51–11:26). | [HW] [?] |
| Battery connector | labelled 电池 ("battery"), pins NTC, 负 (−), 正 (+) | a **three-pin plug**: the battery comes off **without soldering**, and it has a thermistor | [HW] |
| Speaker connector | J13, labelled 喇叭 ("speaker"), S−, S+ | two-pin plug; twisted red and black pair to the speaker in the back panel | [HW] |
| Speaker | — | round, about 28 mm, in the back panel. One owner finds it has "essentially no output below around 250Hz", the weak link rather than the amplifier, and is looking for a better one that fits (CrystalSplice, r/MVaveFM1). | [HW] [?] |
| U12 | `ACC3610S` / `A5441` (or similar; hard to read); `ACC3610S` / `A6151` on another unit under a microscope (video, 20:14), so the first line is the part, the second a lot code | SOP-8 near the USB-C port, next to a 0.1 Ω resistor (R32, `R100`), the kind used to measure current. Perhaps the battery charger or USB power management; no datasheet found under that marking. | [HW] [?] |
| Capacitors | C111 100 µF 10 V; C112, C113 100 µF 16 V | electrolytics | [HW] |
| Jacks | J7, J3 | the two 3.5 mm jacks; the USB-C port beside them | [HW] |

![Back of the board, labelled: battery and its plug, speaker and its plug, U12, R32, capacitors, jacks, USB-C, date stamp](img/teardown/board-back-labelled.jpg)

*Back of the board. [Unlabelled photo](img/teardown/board-back.jpg).*

## A second unit

The owner's second FM-1, opened on 2026-12-05. Its flash also reports the Puya ID; all three of the owner's units
are Puya, so a `B36014` unit is still to be seen. **[HW]**

![Front of the second unit's board](img/teardown/unit2-board-front.jpg)

![Back of the second unit's board: battery, speaker plug (unplugged), U12, date stamp MA 26 08 13](img/teardown/unit2-board-back.jpg)

The board is the same, `DX7 MB V07`, with the same parts in the same places, and **no flash chip** again. What
differs is dates and lot codes, which shows which part of each marking names the part:

| Part | First unit | Second unit | So |
| --- | --- | --- | --- |
| Board stamp (back) | `MA 26 07 10` | `MA 26 08 13` | production date, 2026-08-13 |
| Battery | dated `2026 07 09` | dated `2026 07 31` | same cell, `DTP704060` 2000 mAh, same three-pin plug |
| SoC | `C188612-11B8` | `C188760-11B8` | the first group is a lot code; `11B8` stays |
| Optocoupler | `OCIC P2362 2819` | `OCIC P2362 2623` | the last group is a date code |
| U9 | `344C` / `LYF1` | `344C` / `LYG5` | `344C` is the part (the CS4344, above); the second line a lot code |
| U5 | no readable marking | no readable marking | |

![Around the SoC on the second unit: the antenna wire to P1, the SoC from an angle, the optocoupler, the crystal](img/teardown/unit2-detail-a.jpg)

![By the jacks on the second unit: U5, U9, U6, the optocoupler](img/teardown/unit2-detail-b.jpg)

Close-ups: [the SoC's marking](img/teardown/unit2-soc-marking.jpg), [the SoC from a low angle](img/teardown/unit2-soc-angle.jpg),
[U9](img/teardown/unit2-u9.jpg). From the low angle the contacts are short stubs at the foot of the body, with no
legs bending out from its sides: that fits a **QFN-48** (Q11), though the shot is not level with the board.

## What this settles, and what it doesn't

- **Battery:** replaceable without soldering, on a three-pin plug with a thermistor line. Confirms the earlier report
  ([Hardware Overview](Hardware-Overview.md)).
- **Package (Q11):** most likely **QFN-48**. What shows past the body on all four sides is solder on the pads, not
  LQFP legs, by two commenters' reading, by its length, and by a low-angle photo of the [second unit](#a-second-unit);
  a photo level with the board would make it certain. The marking on this unit,
  `C188612-11B8`, differs from the two read before (`C156211-11A-B`, `C156211-11B8`), so the first group is likely a
  lot code. The part name is not printed on the chip.
- **Flash (Q12):** no separate flash chip on the board; it must be in the package. This unit reports the Puya ID
  `856014` (M-Flasher's device info), so the in-package flash holds at least for Puya units; a `B36014` (UC25HQ80)
  unit opened the same way would show whether the newer part moved onto the board. One owner reports that newer boards
  have no flash chip either (CrystalSplice, r/MVaveFM1, 2026-11-28), so it stays in the package; no photo of one yet.
  A [second Puya unit](#a-second-unit) has none either.
- **TRS MIDI (Q14):** there is an optocoupler by the jacks, the MIDI-in stage. Whether anything drives the jack the
  other way still needs the traces followed. A MIDI out would need no extra chip: it only has to light the LED in the
  receiving device's optocoupler, which a SoC pin can do through resistors (petrichorko, r/synthdiy, 2026-12-01). So
  the absence of a driver chip on the board doesn't rule one out.
- **Audio converter (Q1):** likely settled: **U9 is a separate DAC, a Cirrus Logic CS4344**, on the SoC's I2S lines
  (a commenter's identification, consistent with the package, the marking and the four lines; above). So the
  converter is not the SoC's own. U4 drives the speaker; U5, still unidentified, is likely the headphone amplifier
  between the DAC and the jack, which one owner's failed headphone output with a hot U5 also suggests. The commenter
  believes the output runs at 48 kHz; the wiki's measured rate is about 44,118 Hz ([Audio Output](Audio-Output.md); Q2).
- **To go further** (for someone happy to use a multimeter on an open unit, power off): continuity from U5's pins
  to the headphone jack, from U4's to the speaker plug's S+ and S−, and from U12's to the USB-C power pin and the
  battery's +. A close-up of U5 with light at a low angle may show a faint marking.

## Sources

- Photos and observations: the wiki's owner (sbegueria), one unit opened 2026-11-28 and a second on 2026-12-05. Photos under the wiki's
  [CC BY-SA 4.0](License.md); location data removed.
- The hidden sixth screw: the same teardown.
- Labelled photos: drawn on the same photos for this page; positions read by eye.
- Comments on the teardown post, r/MVaveFM1, 2026-11-28: irregularshed (optocoupler), jvonnieda (QFN), robjasey
  (a dead line output, a hot U5), Cultural-Ad7133 (capacitor leads), sakodak (radio in the SoC), JesusDoesVegas (the
  power switch), JesusHandjobPalms (larger batteries), CrystalSplice (U9 the CS4344, U4 by ChipSourceTek, U2/U3, U5
  as the output stage, the speaker, the power switch, no flash chip on newer boards), jnftech (QFN, for the SoC and
  U5).
- Comments on the cross-post, r/synthdiy, 2026-12-01: petrichorko (a MIDI out driven by the SoC).
- Nicolas Ayastuy's [microscope teardown](https://www.youtube.com/watch?v=dkWq96DqAGg) (YouTube, 2026-12-04; times given as minute:second): the speaker latch, the screen flex, the keypad, the
  battery, and the markings of U4, U9 and U12 under a microscope on a second unit; U5 unreadable. Its author plans a
  follow-up.
- CS4344: Cirrus Logic's [product page](https://cirrus.com/products/cs4344-45-48) (10-pin, 24-bit, 192 kHz stereo
  DAC), checked 2026-11-29.
- SL5316: a supplier listing ([Alibaba](https://electronics.alibaba.com/supplier/5316-ic-datasheet)), checked 2026-11-28; no maker's datasheet found.

---

Unofficial community wiki. Not affiliated with M-VAVE or JieLi. Text under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/); code excerpts keep their own licences ([License](License.md)). Facts are tagged **[HW] [SDK] [RE] [CODE] [?]**: see [Home](Home.md). Found an error? See [Contributing](Contributing.md). [Home](Home.md)
