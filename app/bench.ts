// Only infer simple ANSI ports. Never guess widths for parameterized designs.
type Port = { name: string; input: boolean; width: number; range: string };
export function inferPorts(top: string, files: Record<string, string>) {
  if (!/^[A-Za-z_]\w*$/.test(top)) return [] as Port[];
  const source = Object.values(files)
    .join("\n")
    .replace(/\/\*[\s\S]*?\*\/|\/\/[^\n]*/g, "");
  const header = source.match(
    new RegExp("\\bmodule\\s+" + top + "\\s*\\(([^()]*)\\)\\s*;"),
  )?.[1];
  let direction = "",
    width = "";
  const ports: Port[] = [];
  for (const field of header?.split(",") || []) {
    const match = field
      .trim()
      .match(
        /^(?:(input|output)\s+(?:(?:reg|logic|wire)\s+)?(\[\s*\d+\s*:\s*\d+\s*\])?\s*)?([a-zA-Z_]\w*)$/,
      );
    if (!match || (!direction && !match[1])) {
      return [] as Port[];
    }
    if (match[1]) {
      direction = match[1];
      width = match[2] ? match[2] + " " : "";
    }
    const dims = width.match(/\d+/g);
    const bits = dims ? Math.abs(Number(dims[0]) - Number(dims[1])) + 1 : 1;
    if (!Number.isSafeInteger(bits) || bits > 4096) return [] as Port[];
    ports.push({
      name: match[3],
      input: direction === "input",
      width: bits,
      range: width,
    });
  }
  return ports;
}
export function bench(
  name: string,
  top: string,
  files: Record<string, string>,
  clock = "clk",
  lines = ["// Add stimulus and assertions before running.", "#100 $finish;"],
) {
  const ports = inferPorts(top, files);
  const timed = ports.some((p) => p.input && p.name === clock && p.width === 1);
  const declarations = ports.map(
    (p) =>
      "    " +
      (p.input ? "reg " : "wire ") +
      p.range +
      p.name +
      (p.input ? " = 0" : "") +
      ";",
  );
  const connections = ports.map((p) => "." + p.name + "(" + p.name + ")");
  return [
    "`timescale 1ns/1ps",
    "module " + name + ";",
    ...(ports.length
      ? declarations
      : ["    // Connect ports manually for this module signature."]),
    "    " + top + " dut (" + connections.join(", ") + ");",
    ...(timed ? ["    always #5 " + clock + " = ~" + clock + ";"] : []),
    "    initial begin",
    '        $dumpfile("trace.vcd");',
    "        $dumpvars(0, " + name + ");",
    ...lines.map((line) => "        " + line),
    "    end",
    "endmodule",
    "",
  ].join("\n");
}

export function vectors(
  top: string,
  files: Record<string, string>,
  clock: string,
  rows: Record<string, string>[],
) {
  const ports = inferPorts(top, files);
  const timed = ports.some((p) => p.name === clock && p.width === 1 && p.input);
  const lines: string[] = [];
  let checks = 0;
  for (const [i, row] of rows.entries()) {
    const tests: string[] = [];
    for (const p of ports) {
      const v = Object.hasOwn(row, p.name) ? row[p.name] : "";
      if (!v || (timed && p.name === clock)) continue;
      if (
        !/^[a-f0-9]+$/i.test(v) ||
        BigInt("0x" + v) >= BigInt(1) << BigInt(p.width)
      )
        return "";
      const literal = p.width + "'h" + v;
      if (p.input) lines.push(p.name + " = " + literal + ";");
      else {
        tests.push(
          "if (" +
            p.name +
            " !== " +
            literal +
            ') $fatal(1, "Step ' +
            (i + 1) +
            " expected " +
            p.name +
            " = " +
            v +
            ', got %h", ' +
            p.name +
            ");",
        );
        checks++;
      }
    }
    const outputs = ports.filter((p) => !p.input).map((p) => p.name);
    lines.push(timed ? "@(negedge " + clock + ");" : "#10;");
    if (outputs.length)
      lines.push(
        '$display("Step ' +
          (i + 1) +
          " " +
          outputs.map((name) => name + "=%h").join(" ") +
          '", ' +
          outputs.join(", ") +
          ");",
      );
    lines.push(...tests);
  }
  lines.push(
    '$display("Completed ' +
      rows.length +
      " steps with " +
      checks +
      ' checks");',
    "$finish;",
  );
  const text = bench("studio_tb", top, files, clock, lines);
  return text.length <= 64000 ? text : "";
}
