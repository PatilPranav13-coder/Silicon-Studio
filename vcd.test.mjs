import assert from "node:assert/strict";
import { parse } from "./app/vcd.ts";
assert.equal(parse("bad data"), null);
const trace = parse(
  "$timescale 1ps $end\n$var wire 4 ! data [3:0] $end\n#0\nb0000 !\n#1500\nb1111 !",
);
assert.equal(trace.unit, "ns");
assert.deepEqual(trace.signals[0].points, [
  [0, "0"],
  [1500, "F"],
]);

import { bench } from "./app/bench.ts";
import { readFileSync } from "node:fs";
const generated = bench("test", "pwm", {
  "pwm.v": readFileSync("examples/pwm/pwm.v", "utf8"),
});
assert.match(generated, /pwm dut/);
assert.match(generated, /reg \[3:0\] duty = 0;/);
assert.match(generated, /wire pulse;/);
assert.doesNotMatch(generated, /counter/);

import { diagnostics, counts, graph } from "./app/analysis.ts";
assert.deepEqual(diagnostics("%Error: alu.v:6:24: invalid")[0], {
  file: "alu.v",
  line: 6,
  column: 24,
  message: "invalid",
  warning: false,
});
assert.equal(diagnostics("alu.v:6: ERROR: syntax error")[0].column, 1);
assert.equal(
  diagnostics("%Warning-WIDTH: bank.sv:3:2: width")[0].warning,
  true,
);
const leaf = {
  ports: {},
  netnames: {},
  cells: {
    g: {
      type: "$_AND_",
      connections: { A: ["0"], B: ["0"], Y: [2] },
      port_directions: { A: "input", B: "input", Y: "output" },
    },
  },
};
const chip = {
  modules: {
    leaf,
    top: { cells: { u: { type: "leaf" }, v: { type: "leaf" } } },
  },
};
assert.equal(counts(chip, "top").total, 2);
const model = graph(chip, "leaf");
assert.equal(model.nodes.length, 2);
assert.equal(model.edges[0].bits.length, 2);

import { inferPorts, vectors } from "./app/bench.ts";
const cpu = { "ember.v": readFileSync("examples/ember/ember.v", "utf8") };
assert.equal(inferPorts("ember", cpu).length, 7);
assert.equal(vectors("ember", cpu, "clk", [{ reset: "2" }]), "");
const pattern = vectors("ember", cpu, "clk", [
  { reset: "1", result: "00" },
  { reset: "0", step: "1", instr: "002A", result: "2A" },
]);
assert.match(pattern, /instr = 16'h002A/);
assert.match(pattern, /if \(result !== 8'h2A\)/);
assert.equal(diagnostics("FATAL: tb.sv:5: stall")[0].line, 5);
assert.deepEqual(
  parse(
    "$timescale 1ns $end\n$scope module tb $end\n$var wire 1 ! a $end\n$scope module dut $end\n$var wire 1 % a $end\n#1\n1!",
  ).signals.map((s) => s.name),
  ["tb.a", "tb.dut.a"],
);

assert.equal(diagnostics("tb.sv:52: $finish called at 440000 (1ps)").length, 0);
