export function parse(data: string) {
  const signals = new Map<
    string,
    { name: string; bus: boolean; points: [number, string][] }
  >();
  const [, n, u] = data.match(/\$timescale\s+(\d+)\s*(\w+)/) || [];
  const scope: string[] = [];
  const prefixes = new Map<string, string>();
  const names = new Set<string>(),
    repeated = new Set<string>();
  let end = 0;
  for (const line of data.split("\n")) {
    const a = line.trim().split(/\s+/),
      v = a[0];
    if (v === "$scope") scope.push(a[2]);
    if (v === "$upscope") scope.pop();
    if (v === "$var" && !signals.has(a[3])) {
      const name = a[4] + (a[2] === "1" || a[5] === "$end" ? "" : a[5] || "");
      prefixes.set(a[3], scope.join("."));
      if (names.has(name)) repeated.add(name);
      names.add(name);
      signals.set(a[3], {
        name,
        bus: +a[2] > 1,
        points: [],
      });
    }
    if (v.startsWith("#")) end = +v.slice(1);
    if (/^[01xzB b]/i.test(v)) {
      const bus = v[0].toLowerCase() === "b",
        bits = bus ? v.slice(1) : v[0];
      signals.get(bus ? a[1] : v.slice(1))?.points.push([
        end,
        /^[01]+$/.test(bits)
          ? BigInt("0b" + bits)
              .toString(16)
              .toUpperCase()
          : bits,
      ]);
    }
  }
  if (!u || !(end > 0) || !signals.size) return null;
  for (const [id, signal] of signals) {
    if (repeated.has(signal.name) && prefixes.get(id))
      signal.name = prefixes.get(id) + "." + signal.name;
  }
  const scale = Number(n) * (u === "ps" && end >= 1000 ? 0.001 : 1);
  return {
    signals: Array.from(signals.values()),
    end,
    scale,
    unit: u === "ps" && end >= 1000 ? "ns" : u,
  };
}
