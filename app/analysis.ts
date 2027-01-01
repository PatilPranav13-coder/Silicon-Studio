type Bit = number | string;
type Cell = {
  type: string;
  port_directions: Record<string, string>;
  connections: Record<string, Bit[]>;
};
type Mod = {
  ports: Record<string, { direction: string; bits: Bit[] }>;
  cells: Record<string, Cell>;
  netnames: Record<string, { bits: Bit[]; hide_name: number }>;
};
export type Design = { modules: Record<string, Mod> };
export type Result = { top: string; gates: Design; rtl?: Design; id: string };
export function diagnostics(log: string) {
  const issues: {
    file: string;
    line: number;
    column: number;
    message: string;
    warning: boolean;
  }[] = [];
  for (const line of log.split("\n")) {
    const m = line.match(
      /^%(Error|Warning)(?:-\w+)?:\s*(?:\.\/)?([\w-]+\.s?v):(\d+)(?::(\d+))?:\s*(.*)/i,
    );
    if (m)
      issues.push({
        file: m[2],
        line: +m[3],
        column: +m[4] || 1,
        message: m[5],
        warning: m[1] === "Warning",
      });
    else {
      const y = line.match(
        /^(?:(?:ERROR|FATAL):\s+)?(?:\.\/)?([\w-]+\.s?v):(\d+):\s*(.*)/,
      );
      if (y && !/^\$finish called/.test(y[3]))
        issues.push({
          file: y[1],
          line: +y[2],
          column: 1,
          message: y[3],
          warning: /warning/i.test(y[3]),
        });
    }
  }
  return issues;
}
export function counts(design: Design, top: string) {
  const cache = new Map<string, Map<string, number>>();
  function visit(name: string) {
    const prior = cache.get(name);
    if (prior) return prior;
    const mix = new Map<string, number>();
    cache.set(name, mix);
    for (const cell of Object.values(design.modules[name].cells)) {
      if (Object.hasOwn(design.modules, cell.type)) {
        for (const [k, n] of visit(cell.type))
          mix.set(k, (mix.get(k) || 0) + n);
      } else mix.set(cell.type, (mix.get(cell.type) || 0) + 1);
    }
    return mix;
  }
  const rows = Array.from(visit(top)).sort((a, b) => b[1] - a[1]);
  return {
    rows,
    total: rows.reduce((n, r) => n + r[1], 0),
    storage: rows.reduce(
      (n, [k, v]) => n + (/DFF|LATCH|^\$_SR_/.test(k) ? v : 0),
      0,
    ),
  };
}
export function graph(design: Design, name: string) {
  const mod = design.modules[name];
  const nodes: {
    id: string;
    label: string;
    detail: string;
    child: string;
    pins: string[];
    kind: string;
  }[] = [];
  const sources = new Map<Bit, { id: string; pin: string }[]>(),
    loads = new Map<Bit, { id: string; pin: string }[]>();
  const alias = new Map<Bit, string>();
  for (const [net, v] of Object.entries(mod.netnames))
    if (!v.hide_name)
      v.bits.forEach((bit, i) => {
        if (typeof bit === "number")
          alias.set(bit, net + (v.bits.length > 1 ? "[" + i + "]" : ""));
      });
  function add(label: string, detail: string, kind: string, child = "") {
    const node = {
      id: "n" + nodes.length,
      label,
      detail,
      kind,
      child,
      pins: [] as string[],
    };
    nodes.push(node);
    return (pin: string, bits: Bit[], output: boolean) => {
      const map = output ? sources : loads;
      node.pins.push(
        pin +
          " · " +
          bits
            .map((b) => alias.get(b) ?? (typeof b === "string" ? b : "#" + b))
            .join(", "),
      );
      bits.forEach((b, i) => {
        if (!output && typeof b === "string" && !sources.has(b))
          add(b, "Constant", "constant")("Y", [b], true);
        if (!map.has(b)) map.set(b, []);
        map.get(b)!.push({
          id: node.id,
          pin: pin + (bits.length > 1 ? "[" + i + "]" : ""),
        });
      });
    };
  }
  for (const [p, v] of Object.entries(mod.ports))
    add(p, v.direction + " · " + v.bits.length + " bit", v.direction)(
      p,
      v.bits,
      v.direction === "input",
    );
  for (const [key, c] of Object.entries(mod.cells)) {
    const sub = Object.hasOwn(design.modules, c.type);
    const label = sub ? key : c.type.replace(/^\$_?|_$/g, "").toUpperCase();
    const connect = add(
      label,
      sub ? c.type : key,
      sub ? "module" : /DFF|LATCH/.test(label) ? "register" : "logic",
      sub ? c.type : "",
    );
    for (const [p, bits] of Object.entries(c.connections))
      connect(p, bits, c.port_directions?.[p] === "output");
  }
  const links = new Map<
    string,
    { id: string; sources: string[]; targets: string[]; bits: string[] }
  >();
  for (const [b, targets] of loads)
    for (const src of sources.get(b) || [])
      for (const dst of targets) {
        const id = src.id + "-" + dst.id;
        if (!links.has(id))
          links.set(id, { id, sources: [src.id], targets: [dst.id], bits: [] });
        links.get(id)!.bits.push(src.pin + " → " + dst.pin);
      }
  return { nodes, edges: Array.from(links.values()) };
}
