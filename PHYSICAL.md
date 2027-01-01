# Physical design and chip testing

For the subsequent padded SKY130A run, see [signoff and timing verification](SIGNOFF.md). This page describes the earlier core-only runs and their original settings.

Silicon Studio implements a **digital standard-cell block** from Verilog or synthesizable SystemVerilog. This is a local engineering workflow. The generated stream contains the circuit and routed geometry. A fabricated chip would also need appropriate I/O and power pads, packaging, a qualified process, electrical and physical signoff, and additional verification.

## Build the Ember-8 demonstration

Install the [physical and Sandbox workers](DEVELOPMENT.md#physical-design-and-sandbox). Create a project from the [Ember-8 template](EMBER.md). The example starts with source files and an empty history. To reproduce both core layouts, use steps 4 and 5 below for each kit with pad frame checks disabled. Run **Sandbox → Test routed gates** for each completed layout.

1. Select **Physical** and open **Layout**. After each build the completed implementation appears in Run history. Select a Physical entry to inspect that specific layout. Selecting a result leaves the current design settings unchanged. The earlier layout warning is expected if the PDK differs.
2. Select **Floorplan**, **Placement**, **Clock tree** or **GDSII**. Drag the die to pan, zoom with the controls and use Fit chip to reset. Filter by instance or cell master under Cells. Layers can be hidden independently. Routing demand shows global route usage and overflow by layer.
3. Use **Export GDSII** or download the corresponding DEF, SPEF, mapped and routed netlists, constraints, deck results and logs in Report. A download always belongs to the selected completed job. The layout preview has a geometry budget and indicates omissions. The GDSII stream contains the complete hierarchy.
4. To rerun, select **Physical → Setup**. Choose a validated library, leave fixed core dimensions at zero for automatic sizing, or enter both dimensions in µm. The margin is added on each side. OpenROAD snaps rows to legal sites. The default target utilization is 35%, placement density is 60%, and margin is 4 µm. The minimum side is 36 µm on Nangate45 or 76 µm on SKY130HD for the supplied power grids.
5. Enter clock port `clk` and 10 ns for Ember-8. For combinational designs disable Build clock tree. Click **Build layout**. The progress label and Console follow implementation through checking. If checks need review, inspect the report and change the design or settings before using the stream.

## Sandbox

Choose **Sandbox → Project testbench → Run sandbox** for RTL simulation with Icarus Verilog. A project testbench must instantiate the design and terminate. Use `$fatal` or `$error` to signal a failed check. Use `$dumpfile("trace.vcd")` and `$dumpvars` to capture traces. The Console contains simulator messages. Successful exit alone provides no functional coverage guarantee.

**Scratch testbench** creates an editable `studio_tb` module from simple ANSI ports. The generated draft is saved separately from source files. Select Project testbench to clear the draft. For parameterized or non-ANSI interfaces, connect ports manually. **Test vectors** accepts hexadecimal values and creates a self-checking scratch bench. Blank inputs hold their last value. Blank expected outputs skip comparison. A one-bit clock matching the configured port toggles every 5 ns. Values are checked at the falling edge. Without a matching clock each row lasts 10 ns. Generate the scratch bench to retain the rows as Verilog.

| Ember step | reset | step | instr | Expected result |
|---|---|---|---|---|
| 1 | 1 | 0 | 0000 | 00 |
| 2 | 0 | 1 | 002A | 2A |

The second step loads 42 into register zero. Changing its expectation to 2B should fail. Ctrl Enter runs the RTL sandbox while Sandbox is open.

**Test routed gates** runs the same bench against the selected run's `routed.v` with zero-delay behavioral models generated from the pinned Liberty file. Use matching RTL and physical settings. For the SKY130HD job, choose SKY130HD in Setup, then select the SKY130HD history entry before opening Sandbox. Physical tap cells have no functional signal pins. The simulation excludes delay annotation and checks the implementation netlist, independent of the GDS geometry. Use the post-route reports for delay estimates. Hierarchical testbench references into RTL internals may break after flattening.

## Recorded results

The source is in examples/ember. The design has an external 16-bit instruction bus. Its test program lives in the bench. The two runs used a 10 ns clock and nominal single-corner timing with input and output delays of 10% of the period. OpenRCX extracted wiring capacitance and resistance after detailed routing.

| Measurement | FreePDK45 / Nangate | SKY130 HD |
|---|---:|---:|
| Corner | Typical 1.10 V, 25 °C | TT 1.80 V, 25 °C |
| Die (µm) | 52 × 52 | 113 × 113 |
| GDS cells including top | 50 | 60 |
| Final utilization | 37% | 38% |
| Routed wire (µm) | 4,170 | 8,748 |
| Vias | 3,262 | 2,619 |
| Clock buffers inserted | 7 | 7 |
| Worst setup slack (ns) | +8.2267 | +5.5368 |
| Worst hold slack (ns) | +0.1581 | +0.7028 |
| OpenROAD routing violations | 0 | 0 |
| KLayout deck markers | 0 | 0 |
| Antenna net violations | 0 | 0 |
| VDD and VSS connectivity | Connected | Connected |

Both streams reopened with one top cell named `ember`, matching DEF bounds and no empty cells. Empty routing.drc and antenna.rpt files are expected when the logs report zero violations. The project RTL and zero-delay gate simulations produced `PASS Ember sum=55 final=18`. A separate two-gate half-adder test exercised clockless implementation and produced a 50 × 46 µm die.

The checks use the selected OpenROAD platform decks. FreePDK45 is educational and the open SKY130 platform is experimental. No LVS, foundry signoff, multi-corner analysis, pad frame, SRAM compilation, manual hard-macro placement or tapeout qualification is implied.

## Bugs reproduced and fixed

- A DEF database unit override scaled the Nangate routes relative to its library cells. The exporter now imports DEF on the GDS library grid and rejects a mismatch on any die edge before DRC.
- Technology sites and power connections for inserted taps were missing. The flow loads technology and library definitions, reconnects supplies after insertion and checks both supply networks.
- Parsing large LEF macros could stall the viewer. A line-based size scan and bounded preview geometry keep the two stages separate. The exported stream is checked before publishing.
- Simulator success could mask a testbench error. Sandbox now treats Icarus error reports as failures, clears failed-run traces and distinguishes repeated signal names. The model builder uses physical worker file limits so the 13 MiB SKY130 library can be processed without relaxing RTL sandbox limits.
