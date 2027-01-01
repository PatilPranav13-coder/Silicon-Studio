# Ember-8 on SKY130A

The **10 ns** Ember-8 run passed the implemented open PDK checks. The final stream is a **1,200 × 1,200 µm** die containing a **113 × 113 µm** routed block and **38 passive bond pads**. Its top cell is `ember`. The test program stays in the external testbench.

This is an engineering demonstration on the experimental SKY130 process. The bare pads expose the 1.8 V logic directly. They have no GPIO drivers rated for external operation, ESD clamps or 3.3 V level shifters. Do not send this stream to a foundry as a production design.

## Results

| Check | Measured result |
|---|---|
| RTL and routed gate testbenches | Both produced `PASS Ember sum=55 final=18` |
| Netgen transistor-level LVS | Unique match across 46 cell comparisons and the top |
| Top-level comparison | 470 nets on each side, 449 instances on each side, 38 ports |
| GDS pad connectivity | 19 inputs, 17 outputs and 2 supplies, zero opens or shorts |
| OpenROAD | 0 detailed routing violations, 0 core antenna net violations, VDD and VSS grids connected |
| KLayout | 0 BEOL and grid markers on the padded stream |
| Magic | 0 full DRC markers on the padded stream |
| Block routing | 8,241 µm wire, 2,684 vias, 7 inserted clock buffers, 41% utilization |

| Standard-cell corner | Setup slack (ns) | Hold slack (ns) | Setup / hold TNS (ns) | Reported electrical violations |
|---|---:|---:|---:|---:|
| SS, 1.60 V, 100 °C | +1.3493 | +0.6904 | 0 / 0 | 0 |
| TT, 1.80 V, 25 °C | +5.5962 | +0.6603 | 0 / 0 | 0 |
| FF, 1.95 V, −40 °C | +6.9278 | +0.3961 | 0 / 0 | 0 |

The final GDSII SHA-256 is `ee8d1dcd18e8d28fd0640b1a4fd6bcda722cea5084794c7abfbc038d317aab83`. A fresh build can produce different binary timestamps, placement and timing.

## Open and repeat

Unpack the project archive in an empty directory, then set STORE to its `projects` directory when starting Studio. Use a separate store to avoid overwriting existing project IDs. Open Ember-8. Choose **Physical → Signoff** for the scope, corner reports, physical comparison, pinout and downloads. **Layout → GDSII** shows the pad frame. Choose **Core** to zoom to the logic. The earlier unpadded results remain in Run history.

For a new run, install the workers as described in DEVELOPMENT.md. Select SKY130 HD in **Physical → Setup**. Enable **Build clock tree** and **SKY130A pad frame and signoff checks**, then choose **Build and verify**. The Physical API accepts `physical.signoff=true`, `physical.pdk="sky130hd"`, `physical.clocked=true` and a `physical.padPF` in the range 0.05–2.0 pF. The default pad load is 0.28 pF. The adapter targets single-clock digital designs with at most 96 simple signal pins and reserves VDD and VSS. Use Sandbox before synthesis and Test routed gates afterwards. The gate test is zero-delay and separate from static timing.

## What the checks cover

- Yosys maps the design. OpenROAD places signal terminals on all four sides and sizes the output paths using the slow library. Placement, clock synthesis, routing, supply checks and OpenRCX extraction apply to the core. `final.def`, `final.spef`, `constraints.sdc` and `core.gds` describe that stage.
- KLayout instantiates the SKY130A `sky130_ef_io__bare_pad` cell at 90 µm pitch. Signal feeds use M2 or M3 and vias to M4 at the pad perimeter. M5 connects the supply grid. `pinout.csv` gives names, pad centers and probe points in µm. The terminal and supply connections are probed again on metal and via layers after reading back `final.gds`. The check compares each pad to its intended core landing and requires every terminal to have its own net.
- Magic extracts SPICE directly from the final GDSII. Netgen compares that extraction against OpenROAD's connected CDL and the PDK cell SPICE definitions with the SKY130A setup. Reports include `extracted.spice`, `schematic.cdl`, `lvs.out`, `lvs.json`, `magic.log` and `netgen.log`. Standard deck messages about optional device properties are retained. Raw Netgen success alone cannot establish pad continuity.
- The timing runs use propagated clocks, 1 ns I/O delays, 0.10 ns clock uncertainty and 0.15 ns input transition. A 0.50 pF provisional output load is used during placement. The final analysis replaces it with `chip.sdc` and `chip.spef`. The SPEF retains extracted block parasitics and adds an estimated π section for each signal feed based on length, metal width and the OpenROAD platform RC values, plus 0.28 pF per pad. The pad load is an assumption. All three cell corners use the same nominal interconnect. The reports identify 54 unloaded outputs including clock balancing loads, with zero missing loaded drivers and zero partially annotated drivers.
- Timing, DRC, LVS and pad failures mark a completed run for review. Tool failure or missing required reports stops the job. Inspect `signoff.json` for the combined verdict and the GDS digest.

## Faults reproduced

1. The first output drivers met path timing but violated transition limits at the slow corner. Slow-corner sizing and dedicated output buffers corrected the transition issues.
2. Magic found 34 licon.8a contact violations on the 17 large buffer instances. Changing to the verified 12× buffer and excluding the affected 16× cell cleared the full DRC. No design-rule waiver was used.
3. Removing the clock pad feed from a test copy could still produce a Netgen match. The new independent GDS probes and extracted-port use check both rejected that copy. The readback script can repeat the metal cut in memory.
4. A 5 ns clock on the same routed design produced −3.6507 ns setup slack at the slow corner. The timing check rejected it. The saved design uses 10 ns.
5. The gate VCD caused excessive browser work during project restore. The waveform pane now renders a moving window of visible signals and retains the complete downloadable trace.

## Remaining qualification work

Production use requires suitable active I/O and ESD protection, package and board constraints, qualified RC corners and variation analysis, power integrity and electromigration analysis, full-chip antenna and density checks, seal ring and fill, and foundry-approved verification decks. The current antenna and supply reports apply to the routed core. Pad feed RC is estimated. No manufacturing approval is implied.
