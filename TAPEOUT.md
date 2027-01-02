# Ember-8 with active SKY130A I/O

**Engineering build · hold for review.** Ember-8 reached a routed GDSII and a proposed QFN48 wire map. The full stream has 573 KLayout markers and 1,458,064 supplemental Magic DRC boxes, transistor LVS covers the core, and electrical and assembly qualification remain open. No layout has been submitted for fabrication.

The rebuilt stream from the I/O investigation has SHA-256 `f0a823271e47ca62a88dfe5867e9b70a3c6e4030fa7e8a33e30c126c5c721981`. KLayout found identical layout geometry at zero tolerance compared with the preceding build. The original run produced GDSII SHA-256 `30df2b01d587047f8792fd7b1326b2324d1ac532c38617bce6bf1234b37e93ae`.

## Repeat the run

Create a project from the [Ember-8 template](EMBER.md) and select **Physical**. Once the build below finishes, inspect the results. **Layout** displays the die, **Signoff** has the checks and source reports, and **Package** lets you search for a pin, follow its bond wire, and download the footprint. The viewer caps geometry for responsiveness. Use the downloaded GDS with KLayout for complete geometry.

For a new run, follow the worker setup in [DEVELOPMENT.md](DEVELOPMENT.md). Choose **SKY130 HD** with **Build clock tree**, turn on **SKY130A pad frame and signoff checks** and **Active GPIO, ESD clamps and QFN48**, then choose **Build and verify**. Run the testbench in Sandbox before physical implementation and select **Test routed gates** afterwards. The latter uses the routed core with the powered SKY130 functional GPIO model and ideal supplies. The supply clamp transistors and package parasitics are outside this digital simulation.

The adapter supports one clock, simple digital inputs and outputs, up to 36 signal pins, and the fixed 1.9 mm die and 48-lead wire-bond package. It reserves supply names. Smaller designs leave unassigned package leads open. Keep the passive flow for the earlier [bare pad example](SIGNOFF.md).

## Physical implementation

| Item | Result |
|---|---|
| Top and clock | `ember`, 10 ns, external instruction bus |
| Core and die | 113 × 113 µm inside 1,900 × 1,900 µm |
| GPIO | 19 inputs, 17 outputs, 36 wrapped SKY130 GPIOv2 instances |
| Supply pads | 12 clamped bonds including dedicated VCCD and VSSD |
| Power domains | 1.8 V nominal core, 3.3 V nominal VDDIO and VDDA |
| Metal readback | 1,341 checks on signal feeds, mode straps, rails, pads and core landings |
| Routed block | 0 detailed-route violations, 0 core antenna net violations |
| Core Magic and Netgen | 0 DRC markers, unique match on 470 nets, 449 instances, 38 ports and 46 cell comparisons |
| Digital test | RTL and the routed GPIO model produced `PASS Ember sum=55 final=18` |

The ring uses `sky130_ef_io__gpiov2_pad_wrapped`, the PDK corner and bus slices, and HVC and LVC clamped supply cells. GPIO receivers use drive mode 001 with the output disabled. Drivers use 110 with the input disabled. Local protected ties set high-voltage controls. The core-facing configuration is strapped to VCCD and VSSD. The connector slice joins VCCHIB to VCCD and VSWITCH to VDDIO. Quiet rails connect through the I/O supply structures. The original library defines an empty example under its pad hierarchy. The merge explicitly checks and drops only that named, defined, zero-shape example before checking for other empty cells.

`core.gds`, `final.def`, `schematic.cdl` and `extracted.spice` describe the routed core. `final.gds` includes the active I/O cells. The independent test in `scripts/check-tapeout.py` reads actual M2–M5 drawing layers and vias, bypasses label-based connectivity, and checks for opens and shorts. The `--negative` option deletes the clock feed and bridges the supply rings in memory to check both failure paths. This test verifies macro interfaces. Device connectivity inside the I/O macros still needs full-die LVS.

## Timing and power

The nine core timing reports below include an estimated distributed route to each logic-side GPIO pin. Entries are setup / hold slack in ns. All nine have zero setup and hold total negative slack. A 10 ns clock here does not establish package-pin operation at 100 MHz.

| Standard-cell PVT | Min RC | Nominal RC | Max RC |
|---|---:|---:|---:|
| SS 1.60 V, 100 °C | 1.4847 / 0.6909 | 1.3670 / 0.6852 | 1.2572 / 0.6788 |
| TT 1.80 V, 25 °C | 5.6487 / 0.6561 | 5.6038 / 0.6591 | 5.5621 / 0.6615 |
| FF 1.95 V, −40 °C | 6.9607 / 0.3931 | 6.9328 / 0.3953 | 6.9044 / 0.3973 |

OpenRCX reruns on the same final DEF with three open_pdks rule sets. The `.calibre` suffix belongs to the supplied rules. OpenROAD performs the extraction. Each `core_*.spef` has 414 signal net entries. The sums of the reported net capacitances are 1.145157, 1.273093 and 1.400548 pF. Resistance sums are 19,202.6, 25,570.7 and 34,151.2 Ω. These sums are comparison metrics. They do not represent a single electrical path. The placement flow's `final.spef` remains available separately.

The `io_*.spef` files add π sections from path lengths, widths, via and sheet resistance and edge and area capacitance in the corresponding technology LEFs. The LEFs share some capacitance coefficients. A 0.036793 pF load on each core output uses the larger of the available SS and TT GPIO OUT input capacitances. Input and output delays are 1 ns, clock uncertainty is 0.10 ns and input transition is 0.15 ns. GPIO propagation delay, external loads, wire coupling beyond the core, package pin timing and variation still need modeling. The kit has no matching fast GPIO library at the requested 3.3 V I/O operating point.

| PVT / RC | Core power (mW) | VDD drop (mV) | VSS rise (mV) | Estimated total loss (mV) |
|---|---:|---:|---:|---:|
| SS / max | 0.2983 | 0.279 | 0.246 | 3.45 |
| TT / nominal | 0.3750 | 0.207 | 0.169 | 2.96 |
| FF / min | 0.4313 | 0.131 | 0.099 | 2.28 |

OpenROAD propagates 0.1 input transitions per cycle and 50% duty to estimate vectorless core power. PDNSim uses one source at each actual core grid landing and explicit corner wire and via resistances. The last column adds worst grid drop and ground rise to a lumped estimate for core feeds and bonds. The 5% screening budget is configurable. See `voltages.csv`, `currents.csv` and `power_*.rpt`. Segment current alone cannot qualify electromigration. Exclusions include internal pad and lead-frame resistance, I/O and simultaneous switching currents, dynamic IR, board impedance and thermal effects.

The separate GPIO delay estimate in `gpio_delays.csv` uses the selected PDK Liberty arcs, a provisional 0.15 ns transition and 5 pF external output load plus the pad capacitance. The input estimate uses the associated SPEF net capacitance. Bilinear interpolation gives maximum PAD-to-IN and OUT-to-PAD delays of **2.29 ns and 6.32 ns** at SS / 3.0 V, and **1.44 ns and 4.18 ns** at TT / 3.3 V. These are individual arc estimates. External instruction memory and board delay, clock arrival, slew and load require a complete interface timing budget.

## Package proposal

`bonds.csv` pairs each lead, finger and die pad in the package-centered, +Y-up coordinate system in µm. `pinout.csv` uses the lower-left die origin. `bondmap.svg` is a top view with pin 1 at upper left and counterclockwise numbering. The KiCad land pattern uses a 7 mm body, 0.5 mm pitch, and four stencil apertures on a 4 mm exposed paddle. Pin 49 is unassigned pending substrate and attach review. VCCD, VDDA and VDDIO must be powered as intended, with all ground returns provided. No package part number or vendor dimensions were supplied.

The provisional model uses 25 µm gold wire with 20% added length for loops, a resistivity of 2.44 × 10⁻⁸ Ω·m, and 1 nH/mm. `bonds.spice` contains individual series R and L elements between numbered die and finger nodes. The 48 center lines have no projected crossings. Minimum spacing is 80.18 µm and the longest estimated loop is 2.152 mm. Confirm pad openings, ball diameter, die attach, loop heights, sweep, insulation, substrate and stencil geometry with the selected assembly house.

## Defects found and release blockers

- The first placement crowded control straps at adjacent corners, shorting supplies and signals. Additional 100 µm bus sections at each end cleared the shorts. Top-level bond landing geometry keeps repeated hierarchical pad instances distinguishable.
- The powered GPIO model expanded the Icarus executable to 10,306,648 bytes. The isolated worker now allows up to 16 MiB during packaged compilation and drops back to 8 MiB for execution. The 32 MiB temporary disk cap is unchanged.
- PDNSim initially rejected zero via resistances. Loading the technology LEF resistances explicitly resolved the issue. Power and timing runs now stop on missing or malformed reports.
- All 573 KLayout findings also occur on isolated library cells. See the [I/O investigation](#io-marker-investigation) below. All remain open.
- The supplemental `scripts/check-die.tcl` run on the assembled die reported 1,458,064 boxes across 40 rule messages. LV to MV diffusion spacing accounted for 968,963 boxes. Magic reported off-grid input and snapped some geometry during import. These are repeated geometry reports. The KLayout comparison does not establish the origin of the Magic findings. To collect rule counts and sample locations, run the supplemental script from your physical job directory with the SKY130A magicrc loaded and `CHIP_TOP=ember`. The Studio Magic metric is the separate core result.
- Keep the design on hold until the library and deck have been reconciled and a qualified full-chip DRC and device LVS pass is available. Additional work includes ESD current-path and clamp sizing review, power-up sequencing, HBM/CDM, latch-up, pad timing, dynamic supply and electromigration checks, die-level antenna and density checks, fill, seal ring, scribe and vendor package approval.


## I/O marker investigation

**No additional KLayout marker was attributable to Studio routing or pad placement on Ember-8.** The 573 entries are hierarchical report findings. A marker in a shared cell can describe geometry used at multiple physical locations. No count was subtracted from the signoff total.

The earlier comparison removed the core and generated wires from the final stream. That control retains the imported pad geometry and its placement. An import error or a collision between adjacent pads could survive that test.

The active worker now reads the four SKY130A I/O streams again from the pinned PDK. It places a single copy of each of the 11 used masters in a separate layout, with 100 µm between bounding boxes, preserving shared child cells. It compares each hierarchy against the streamed master at zero coordinate tolerance. Only the known empty example cell is normalized for this comparison, after writing the reference. All 11 hierarchies matched.

Repeating the M1–M4 spacing operations from the installed KLayout deck on these isolated masters reproduced every finding. There were 572 direct matches and one exact match after transforming both edges from the VCCD pad to the die. No findings occurred on only one side.

| Metal | Narrow spacing | Wide to narrow | Wide spacing | Total |
| --- | ---: | ---: | ---: | ---: |
| M1 | 3 | 264 | 4 | 271 |
| M2 | 7 | 199 | 3 | 209 |
| M3 | 0 | 72 | 1 | 73 |
| M4 | 0 | 20 | 0 | 20 |
| Total | 10 | 555 | 8 | 573 |

The wide rules are `m1.3ab`, `m2.3ab`, `m3.3ab` and `m4.5ab`. The narrow findings are `m1.2` and `m2.2`. The deck shrinks each metal region by 1.5 µm and grows it back by 1.5 µm to derive wide metal. Subtraction produces the narrow region. The wide and narrow boundaries can meet inside one continuous drawing. A diagnostic check of the unsplit metal at the ordinary minimum spacings (0.14 µm on M1/M2, 0.30 µm on M3/M4) returned zero findings. That diagnostic does not check the larger 0.28 µm and 0.40 µm requirements.

On the unrouted ring, 565 reported edge pairs touched or intersected. Four more had positive distances below the 1 nm database unit. The other four had segment distances of 2.236 nm on M1 and 141.135–141.306 nm on M2. Each of those four pairs had its entire bounding box, expanded by 1 nm, inside the original drawing-purpose metal. These numbers measure derived segments. They cannot establish wire clearance or authorize a waiver.

The parent-level M3 finding maps to `sky130_ef_io__vccd_lvc_clamped_pad` under `r90 245965,852000` in nm. The two local edges overlap at x = 50.755 µm. The deck's layer wildcard includes `met3.res` (70/13). In a separate diagnostic run, excluding just 70/13 from the M3 spacing input removed only this finding. The installed deck, GDS, layers and thresholds are unchanged. A qualified deck and PDK review are still required.

As a negative control, a disposable layout copy received two M1 gaps of 80 nm in otherwise empty space. The spacing replay reported two new `m1.2` markers at the top level. Both comparisons retained the original 573 matches, and the ring checker exited with code 1. Separate clock-open and supply-short tests were also detected.

With the active job directory available, follow [the verification steps](DEVELOPMENT.md#active-sky130a-worker). Keep `checks.lyrdb`, `io-library.lyrdb`, `io-origin.json`, `verification.log`, `signoff.json` and `final.gds` together.
