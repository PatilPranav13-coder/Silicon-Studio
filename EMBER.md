# Ember-8 processor review

Ember is a small educational processor with an external 16-bit instruction input and 8-bit program counter. The bank module holds four 8-bit registers with two combinational reads and a synchronous write. The ALU implements immediate load, add, subtract, XOR, AND, OR and shift. The core supports branch-if-nonzero, clock enable, halt and synchronous reset. The testbench supplies the program. Its ROM is outside the synthesized processor.

## Reproducing the test

Choose **New**, name the project Ember-8, select the **Ember-8** template and create the project. The template loads [ember.v, alu.v, bank.v and tb.sv](examples/ember) with top `ember`, bench `tb`, clock `clk` and a 10 ns period. Choose **Verify**, **Synthesize** and **Run**. Check Console for `PASS Ember sum=55 final=18`. The separate **Analyze** run needs the [Nangate45 Liberty file](TOOLS.md#optional-mapped-analysis). Open Circuit and select execute to inspect the ALU or registers for the bank.

The browser test deliberately corrupted the addition on alu.v line 6. Problems selected the right file and cursor line. Run `python ember_browser.py` against a disposable store to repeat this diagnostic test. Verification passed after correction. Verilator reached 445 ns, checked stalls, all ten loop sums, taken and untaken branches, bitwise results, shift, halt and reset. The loop produced 55, then the remaining instructions yielded 18 before reset.

## What the tools measured

Yosys 0.52 reported 396 hierarchical generic cells including 41 storage cells. That matches 32 register bits, 8 program-counter bits and the halt flag. The UI total matched Yosys. The separately flattened Nangate45 typical mapping yielded 530.936 µm² of standard cells. OpenSTA reported +9.2055 ns setup slack and 89.4 µW estimated power at 10 ns. See TOOLS.md for assumptions. These estimates exclude physical layout and are unsuitable for signoff.

## Issues found and corrected

- Constant bits in the program-counter increment recursively generated new constant drivers and crashed rendering. The graph now creates one driver per constant value.
- Switching from the processor to its ALU briefly rendered old node coordinates against new data. A layout is now attached to its exact graph.
- A failed rerun could make an earlier successful result appear to match a newer revision. Only successful runs now update the displayed artifact's source signature.

The waveform viewer still shares aliases and works best on short traces. Diagram rendering is limited to 800 nodes and 2,400 connection bundles per module. Logic editing is single-bit combinational only. The project belongs to the signed-in account on this local server. See [physical implementation](PHYSICAL.md) for the routed gates, measured timing and GDSII checks. Production isolation and silicon validation remain open.
