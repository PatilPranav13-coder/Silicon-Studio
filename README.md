# Silicon Studio

Silicon Studio is a local workbench for designing digital chips. Write Verilog or SystemVerilog, simulate a testbench, inspect synthesized circuits, and take a design through placement, routing and GDSII export. The repository includes a [PWM controller](examples/pwm) and [Ember-8 processor](examples/ember) with testbenches.

**Development preview for one trusted user.** Keep the API and frontend on loopback. The server has no authentication or per-user project isolation. Use trusted designs only. The experimental physical checks do not establish manufacturing approval.

## Get started

1. Follow [local setup](DEVELOPMENT.md) and the [EDA tool instructions](TOOLS.md). The tested platform uses Linux x86-64, Node 24 and Python 3.12. Install the optional Docker workers for Sandbox and Physical.
2. Start the API and frontend in separate terminals. Open [localhost on port 3000](http://localhost:3000) and choose the 4-bit Counter or **New**.
3. Edit the design and testbench, set both module names, then choose **Verify**, **Run** and **Synthesize**. Select a history entry for its output and console log. Click the timing plot to sample hexadecimal values.
4. To try Ember-8, use the three design sources and the testbench from [examples/ember](examples/ember). Set the top to `ember`, the bench to `tb` and the clock to `clk`. See the [test report](EMBER.md) for expected results.

**Ctrl S** saves, **Ctrl K** searches commands and **Ctrl Enter** simulates. The workspace marks results from earlier design revisions after edits.

[Architecture](ARCHITECTURE.md) · [Roadmap](ROADMAP.md) · [PWM design review](REVIEW.md)

## Active GPIO and QFN48

See the [Ember-8 engineering build and release blockers](TAPEOUT.md) for active SKY130A pads, ESD clamps, the nine timing checks, static power analysis and package files.

## SKY130A signoff

See [Ember-8 with bond pads, transistor LVS and three timing corners](SIGNOFF.md) for measurements, limitations and instructions. The optional worker is described in DEVELOPMENT.md.

## Design and inspection

- Select **Logic** to draw a single-bit combinational circuit. Add ports and gates, drag blocks, and connect a right pin to a left pin. Fan-out is supported. Click a connected input to disconnect. Use Create HDL to generate a new module and enter its name as Top module. The generated file is a snapshot. Later canvas changes require a fresh export.
- **Verify** runs lint. Click a source location in Problems to jump to it in Monaco. Unlocated diagnostics remain in Console.
- **Synthesize** produces the Circuit tab. Switch between optimized RTL and generic gates, select a node to inspect pins and highlight connections, and double-click a module or choose an instance in the report to descend. Use breadcrumbs to return. Counts include nested instances. Download CSV from the report. Earlier projects need re-synthesis to get the RTL view.
- **Analyze** performs a separate flattened technology mapping and pre-layout estimate using a locally provisioned Nangate45 typical library. See TOOLS.md. Set the clock name and period first. The Timing tab shows estimates and the worst reported setup path. A project without a timed register path cannot produce a complete report.
- **Physical** manages digital process profiles, runs Yosys, OpenROAD and KLayout, and opens the floorplan, placement, clock and GDSII views. See [physical design and chip testing](PHYSICAL.md) for the two Ember-8 layouts and their check results.
- **Sandbox** runs RTL or zero-delay routed gates in an isolated Icarus worker. Supply a project bench, edit a separate scratch bench or generate checks from test vectors. See DEVELOPMENT.md for provisioning.

Read [the Ember-8 test report](EMBER.md) for the processor example. To reopen packaged projects, extract the designs ZIP in the application directory while the server is stopped, keeping the projects/ subdirectory. Back up matching project IDs first.
