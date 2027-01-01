# Silicon Studio

Silicon Studio is a workbench for designing digital chips. Write Verilog or SystemVerilog, simulate a testbench, inspect synthesized circuits, and take a design through placement, routing and GDSII export. The repository includes a [PWM controller](examples/pwm) and [Ember-8 processor](examples/ember) with testbenches.

**Deployment options.** Use loopback for development or follow the [HTTPS deployment guide](PRODUCTION.md) for a private team. Accounts have private projects, run history, downloads and resource quotas. Use trusted designs only. The experimental physical checks do not establish manufacturing approval.

## Get started

1. On Linux x86-64 with Node 24, Python 3.12 and Docker, run `./setup.sh`. See [local setup](DEVELOPMENT.md) for the Landlock alternative and the extra workers for Sandbox and Physical.
2. Start the API and frontend in separate terminals using the commands printed by setup. Open [localhost on port 3000](http://localhost:3000) and create an account. An empty workspace opens the 4-bit Counter.
3. Edit the design and testbench, set both module names, then choose **Verify**, **Run** and **Synthesize**. Select a history entry for its output and console log. Click the timing plot to sample hexadecimal values.
4. Choose **New**, enter a name and select **Ember-8** or **PWM controller**. Each template copies the checked-in sources, testbench and settings into an independent project. Run Ember-8 and check Console for `PASS Ember sum=55 final=18`. See the [test report](EMBER.md).

**Ctrl S** saves, **Ctrl K** searches commands and **Ctrl Enter** simulates. The workspace marks results from earlier design revisions after edits.

**Upgrading an existing store?** Existing designs stay private until the operator assigns each one to an account. See [accounts, migration, quotas and job recovery](ACCOUNTS.md) before upgrading. Sign in to see your projects or retry an interrupted run.

[Architecture](ARCHITECTURE.md) · [Roadmap](ROADMAP.md) · [PWM design review](REVIEW.md)

## Active GPIO and QFN48

See the [Ember-8 engineering build and release blockers](TAPEOUT.md) for active SKY130A pads, ESD clamps, the nine timing checks, static power analysis and package files.

## SKY130A signoff

See [Ember-8 with bond pads, transistor LVS and three timing corners](SIGNOFF.md) for measurements, limitations and instructions. The optional worker is described in DEVELOPMENT.md.

## Design and inspection

- Select **Logic** to draw a single-bit combinational circuit. Add ports and gates, drag blocks, and connect a right pin to a left pin. Fan-out is supported. Click a connected input to disconnect. Use Create HDL to generate a new module and enter its name as Top module. The generated file is a snapshot. Later canvas changes require a fresh export.
- **Verify** runs lint. Click a source location in Problems to jump to it in Monaco. Unlocated diagnostics remain in Console.
- **Run** accepts a clean testbench exit without a waveform. Use `$dumpfile("trace.vcd")` and `$dumpvars` to enable Waveforms.
- **Synthesize** produces the Circuit tab. Switch between optimized RTL and generic gates, select a node to inspect pins and highlight connections, and double-click a module or choose an instance in the report to descend. Use breadcrumbs to return. Counts include nested instances. Download CSV from the report. Earlier projects need re-synthesis to get the RTL view.
- **Analyze** performs a separate flattened technology mapping and pre-layout estimate using a locally provisioned Nangate45 typical library. See TOOLS.md. Set the clock name and period first. The Timing tab shows estimates and the worst reported setup path. A project without a timed register path cannot produce a complete report.
- **Physical** manages digital process profiles, runs Yosys, OpenROAD and KLayout, and opens the floorplan, placement, clock and GDSII views. See [physical design and chip testing](PHYSICAL.md) for the two Ember-8 layouts and their check results.
- **Sandbox** runs RTL or zero-delay routed gates in an isolated Icarus worker. Supply a project bench, edit a separate scratch bench or generate checks from test vectors. See DEVELOPMENT.md for provisioning.

## License

[ISC](LICENSE) covers the Studio code. External EDA tools, libraries and process kits have their own licenses.
