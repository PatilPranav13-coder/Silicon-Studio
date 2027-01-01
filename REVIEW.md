# Design review — 4-bit PWM controller

Starting in Chromium with New → Blank, I wrote a PWM module, selected the top, added a SystemVerilog testbench, ran Verify, Run and Synthesize, then reopened the results. The test samples every cycle for duty values 0 through 15. It inverts the request after the fourth sample of each frame to check that outputs only change duty on frame boundaries. The maximum high time is 15/16 of a frame. See examples/pwm for the original HDL.

## Findings and changes

- Adding a testbench instantiated the example counter in an unrelated project. The template now connects simple ANSI ports on the chosen top and creates a clock for a scalar clk input. Complex declarations require manual connections. Stimulus and assertions are still the designer's job.
- Verify checked only design sources. It now separately checks the selected testbench when present. Run enables Verilator assertions and explains when no testbench is present.
- Outputs remained visible after edits without indicating which design they belonged to. The viewer compares the current design with the run snapshot. A failed rerun of identical inputs can still leave the previous successful output visible. Check Run history for status.
- Blank projects used a fixed design.v filename. Rename and Remove now work from Active file. Renaming a file leaves its module names unchanged.
- VCD and netlist files were only accessible from backend storage. Both have download controls now.
- A late save response could mark newer edits saved. The client now serializes explicit and automatic saves and checks that the saved revision is still current.

## Remaining work in priority order

1. Keep the backend private. Host filesystem isolation is unavailable in this Cloud runtime. Use only trusted designs. Add independent sandbox workers and access controls before sharing.
2. Recover interrupted jobs, show the source and timestamp for each result, and add a source diff. Multiple tabs can still overwrite one another.
3. Add elaborated instance hierarchy, clickable diagnostics, waveform decimation for large traces, and dedicated handling for unknown and high-impedance values.
4. The original PWM review stopped at generic synthesis. See PHYSICAL.md for the subsequent Ember-8 layout demonstration and remaining signoff work.
