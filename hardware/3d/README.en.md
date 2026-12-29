# Pi Modem · Antenna plates and mounts

[Italiano](README.md) · [Pi Modem](../../README.en.md) · [Illustrated R3.1 guide and A4 template](shelf-r3.1/Assembly-R3.1.pdf)

For the Raspberry Pi 5 stack, print **one base and one of the two top plates**. The adjustable shelf is a separate build for four freestanding antennas. All printed parts are optional for the software installation.

## Stack plates

![STL top views. Four engraved holes on the left with ANT2 and ANT3 above ANT0 and ANT1. Five unlabelled holes on the right.](plates/compare.svg)

Green rings highlight the SMA openings in these views taken from the STL models.

| Part | How to identify it | Source | Print |
|---|---|---|---|
| **4 labelled antennas** | ANT0–ANT3 engraved 0.4 mm deep. Hole spacing 84 × 84 mm | [SCAD](plates/placca_5g_ant0_ant3.scad) | [STL](plates/placca_5g_ant0_ant3.stl) |
| **5 unlabelled antennas** | Staggered 3 + 2 layout. The outer holes in the row of three move inwards by 16 mm in X and 12 mm in Y compared with the first revision | [SCAD](plates/placca_antenne_5g.scad) | [STL](plates/placca_antenne_5g.stl) |
| **Raspberry Pi 5 base** | Ø3.2 mm board holes on a 58 × 49 mm pattern. Check the spacing before reusing an older base | [SCAD](plates/placca_base_pi.scad) | [STL](plates/placca_base_pi.stl) |

All three plates measure **156 × 126 × 2 mm**. The four M2.5 standoffs fit Ø3 mm holes centred 7 mm from the edges, spaced 142 × 112 mm apart. Both top plates have a Ø38 mm opening, Ø3.4 mm fan holes on a 32 × 32 mm pattern and a 60 × 50 mm support pattern.

- **Before printing**, measure the SMA thread and allow space for its nut and washer. The nominal diameter is 6.5 mm. The circle that fits inside the polygonal STL opening measures about 6.24 mm before print tolerances. Test a single hole if clearance is tight.
- **Before wiring**, match the labels to your modem ports. They are mechanical references. Edit `porta_*` in the SCAD to reassign the numbers without moving the holes. Use Liberation Sans Bold for the lettering.

## Four coaxial cable clips

[P2S project](clips/Fermagli-5G-P2S.3mf) · [SCAD](clips/Fermagli.scad) · [6 STL files](clips/STL)

<p align="center">
  <a href="clips/Coppie.png"><img src="clips/Coppie.png" width="48%" alt="Separate bars for two pairs of cables"></a>
  <a href="clips/Montaggio.png"><img src="clips/Montaggio.png" width="48%" alt="One frame holding all four cables"></a>
</p>

1. Measure the free cable jacket. The design assumes Ø2.5 mm. Check clearance with PLA on plate 1 and flex with PETG-GF on plate 2. Slip the cable in sideways. It should slide without marks or compression.
2. Choose plate 4 for two bars at different heights, one for ANT0–ANT1 and one for ANT2–ANT3. Use the frame on plate 3 if all four straight sections share a common height.
3. Plate 5 holds a transition guide and two compact guides. Plate 6 has two guides for double-sided tape. Leave the fan opening clear and the connectors free of tension. Use these clips for cable routing only.

## R3.1 adjustable shelf

**[English assembly guide](shelf-r3.1/Assembly-R3.1.pdf)** · [Guida in italiano](shelf-r3.1/Montaggio-R3.1.pdf) · [SCAD](shelf-r3.1/Mensola.scad) · [14 STL files](shelf-r3.1/STL)

<p align="center">
  <a href="shelf-r3.1/Orientata.png"><img src="shelf-r3.1/Orientata.png" width="48%" alt="Shelf turned on its bracket and backing plate"></a>
  <a href="shelf-r3.1/Aperta.png"><img src="shelf-r3.1/Aperta.png" width="48%" alt="Cover raised to access the four antenna seats"></a>
</p>

Check the [Ø35 mm base](shelf-r3.1/Sede.png), [seat cross-section](shelf-r3.1/Sezione.png) and [pivot](shelf-r3.1/Snodo.png). Print page 5 of the guide on A4 at 100%. Measure the 100 mm scale and compare the two centres, 144 mm apart, with the printed bracket.

| P2S project | What to print |
|---|---|
| [Full R3.1 build, 10 plates](shelf-r3.1/Mensola-R3.1-P2S-10-piatti-12h.3mf) | PLA fit checks on plates 1–4. In PETG-GF, plate 5 holds four short pins and the long retainer, 6 the axle, 7 the bracket, 8 the backing plate, 9 the cover and 10 the shelf |
| [36% bracket](shelf-r3.1/Staffa-R3.1-P2S-36.3mf) | Single replacement with cubic infill, matching plate 7 |
| [40% bracket](shelf-r3.1/Staffa-R3.1-P2S-40.3mf) | Same geometry with rectilinear infill. Choose one bracket |

The slicer estimates about 11 h 27 min for the longest plate in the full project. The 12 h target in the filename applies per plate. Supply two M5 through bolts, wide washers, locknuts, a Ø8 stainless steel pin measuring 160 mm under the head and an R-clip. Use the PLA pin on plate 2 for fit checks only.

### PETG-GF indexing pin

[P2S project](pin-petg-gf/Spina-R31-P2S.3mf) · [SCAD](pin-petg-gf/Spina-R31.scad) · [3 STL files](pin-petg-gf/STL) · [Insertion](pin-petg-gf/01-Inserimento.png) · [Engagement](pin-petg-gf/02-Aggancio.png)

This bench-test prototype replaces only the indexing pin and R-clip. **Keep the Ø22 load-bearing axle and its long retainer in place**.

1. Print the short sample and clip on plate 1. Once cool, test the sample through one bracket arm and check clip engagement. Stop if parts crack, require force or slip apart.
2. Print the long pin and matching clip on plate 2. Keep the pin horizontal at 100% scale with 0.20 mm layers, five walls and solid infill.
3. Support the shelf. Insert the pin from above with the long flat facing the panel and the arrow pointing down on the axle side. Check that about 12 mm protrude below. Slide the clip from the axle towards the panel until both teeth engage. Check retention.

Geometric checks cover all seven positions from −45° to +45° in 15° steps and cover travel from 0° to 90°. Strength, wear and outdoor performance still require physical testing.

## Files and verification

- Open the 3MF files **as projects** in Bambu Studio. Before slicing, check the P2S, 0.4 mm nozzle, textured PEI plate and filament assignments. The projects use TINMORRY PETG-GF White and, where needed, Generic PLA. The stack plates come in SCAD and STL.
- [Estimated time and material per plate](estimates.csv). All 20 plates sliced successfully. The CLI warning `Invalid T command (T65535)` refers to the original P2S profile returning filament to the AMS after the last layer. The archives contain no print-ready G-code files or credentials.
- All 26 STL files were checked against OpenSCAD exports and all 33 project objects against their STL files. After changing a SCAD source, export fresh meshes, replace them in the project and recheck the fit.
- Run `shasum -a 256 -c SHA256SUMS` from this directory to verify the downloaded files. To export a single part, try `openscad -D 'parte="staffa"' -o staffa.stl shelf-r3.1/Mensola.scad`.
