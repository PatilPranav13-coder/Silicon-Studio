# Ember-8 with active SKY130A I/O

**Engineering build · hold for review.** Ember-8 reached a routed GDSII and a proposed QFN48 wire map. The full stream has 573 KLayout markers and 1,458,064 supplemental Magic DRC boxes, transistor LVS covers the core, and electrical and assembly qualification remain open. No layout has been submitted for fabrication.

The original run produced GDSII SHA-256 `30df2b01d587047f8792fd7b1326b2324d1ac532c38617bce6bf1234b37e93ae`.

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
- KLayout flagged 3 m1.2, 268 m1.3ab, 7 m2.2, 202 m2.3ab, 73 m3.3ab and 20 m4.5ab markers. Removing the routed core and all generated wires and rerunning these six spacing checks on the I/O ring reproduced all 573 markers. One M3 marker moved from the rotated VCCD pad into the parent report. Its two edges match in die coordinates. A second build from the Ember-8 example had identical layout geometry and the same 573 findings with KLayout 0.30.14. The [comparison script](scripts/check-io-origin.py) now exits with an error if any marker on either layout lacks a match. No rule was waived and no PDK devices were edited.
- The supplemental `scripts/check-die.tcl` run on the assembled die reported 1,458,064 boxes across 40 rule messages. LV to MV diffusion spacing accounted for 968,963 boxes. These are repeated geometry reports. The KLayout comparison does not establish the origin of the Magic findings. To collect rule counts and sample locations, run the supplemental script from your physical job directory with the SKY130A magicrc loaded and `CHIP_TOP=ember`. The Studio Magic metric is the separate core result.
- Keep the design on hold until the library and deck have been reconciled and a qualified full-chip DRC and device LVS pass is available. Additional work includes ESD current-path and clamp sizing review, power-up sequencing, HBM/CDM, latch-up, pad timing, dynamic supply and electromigration checks, die-level antenna and density checks, fill, seal ring, scribe and vendor package approval.
