import { useState, useRef } from "react";
export type Gate = {
  id: string;
  kind: string;
  x: number;
  y: number;
  pins: string[];
};
const ops: Record<string, string> = { AND: "&", OR: "|", XOR: "^", NOT: "~" };
function arity(kind: string) {
  return kind === "Input" ? 0 : kind === "Output" || kind === "NOT" ? 1 : 2;
}
export function generate(nodes: Gate[], name: string) {
  const ports: string[] = [],
    body: string[] = [],
    done = new Set<string>(),
    active = new Set<string>();
  function visit(id: string) {
    if (done.has(id)) return;
    if (active.has(id)) throw Error("Combinational loop at " + id);
    const n = nodes.find((g) => g.id === id);
    if (!n) throw Error("Connect every input pin.");
    active.add(id);
    for (let i = 0; i < arity(n.kind); i++) visit(n.pins[i]);
    active.delete(id);
    done.add(id);
    if (n.kind === "Input") ports.push("input wire " + id);
    else if (n.kind === "Output") {
      ports.push("output wire " + id);
      body.push("    assign " + id + " = " + n.pins[0] + ";");
    } else
      body.push(
        "    wire " +
          id +
          " = " +
          (n.kind === "NOT"
            ? "~" + n.pins[0]
            : n.pins.join(" " + ops[n.kind] + " ")) +
          ";",
      );
  }
  if (!nodes.some((n) => n.kind === "Output"))
    throw Error("Add an output first.");
  nodes.forEach((n) => visit(n.id));
  return (
    "// Generated from the Logic canvas\nmodule " +
    name +
    " (\n    " +
    ports.join(",\n    ") +
    "\n);\n" +
    body.join("\n") +
    "\nendmodule\n"
  );
}
export default function Logic({
  nodes,
  update,
  write,
}: {
  nodes: Gate[];
  update: (nodes: Gate[]) => void;
  write: (name: string, text: string) => void;
}) {
  const [wire, W] = useState(""),
    [selected, S] = useState(""),
    [msg, M] = useState("");
  const drag = useRef<{ id: string; x: number; y: number } | null>(null);
  function add(kind: string) {
    if (nodes.length >= 128) return M("Canvas limit reached");
    const prefix = kind === "Input" ? "in" : kind === "Output" ? "out" : "w";
    let i = 0;
    while (nodes.some((n) => n.id === prefix + i)) i++;
    const id = prefix + i;
    const x = kind === "Input" ? 40 : kind === "Output" ? 545 : 285;
    const y = 45 + nodes.filter((n) => n.x === x).length * 86;
    update([...nodes, { id, kind, x, y, pins: Array(arity(kind)).fill("") }]);
    S(id);
    M("");
  }
  function connect(n: Gate, i: number) {
    if (wire === n.id) return;
    update(
      nodes.map((g) =>
        g !== n
          ? g
          : { ...g, pins: g.pins.map((v, k) => (k === i ? wire : v)) },
      ),
    );
    W("");
    M("");
  }
  function remove() {
    update(
      nodes
        .filter((n) => n.id !== selected)
        .map((n) => ({
          ...n,
          pins: n.pins.map((id) => (id === selected ? "" : id)),
        })),
    );
    W("");
    S("");
  }
  const pos = (n: Gate, i: number) =>
    n.y + (n.pins.length === 2 ? 18 + 24 * i : 30);
  return (
    <section className="logic">
      <div className="cbar">
        {["Input", ...Object.keys(ops), "Output"].map((k) => (
          <button key={k} onClick={() => add(k)}>
            + {k}
          </button>
        ))}
        <button disabled={!selected} onClick={remove}>
          Delete
        </button>
        <button
          className="primary"
          onClick={() => {
            try {
              const name = prompt("New module name", "logic_block");
              if (!name) return;
              if (!/^[A-Za-z_]\w{0,63}$/.test(name))
                throw Error("Use a Verilog identifier");
              write(name, generate(nodes, name));
            } catch (e) {
              M(String(e));
            }
          }}
        >
          Create HDL
        </button>
      </div>
      <p>
        {msg ||
          (wire
            ? "Connecting " + wire + " · select a left pin"
            : "Drag blocks. Click a right pin then a left pin to connect. Click a wired left pin to disconnect.")}
      </p>
      <div className="plot">
        <svg
          width="1450"
          height={Math.max(680, ...nodes.map((n) => n.y + 150))}
          onPointerMove={(e) => {
            const d = drag.current;
            if (!d || !e.buttons) return;
            const b = e.currentTarget.getBoundingClientRect();
            update(
              nodes.map((n) =>
                n.id !== d.id
                  ? n
                  : {
                      ...n,
                      x: Math.max(12, Math.min(1300, e.clientX - b.left - d.x)),
                      y: Math.max(8, e.clientY - b.top - d.y),
                    },
              ),
            );
          }}
          onPointerUp={() => (drag.current = null)}
        >
          {nodes.map((n) =>
            n.pins.map((id, i) => {
              const a = nodes.find((o) => o.id === id);
              if (!a) return null;
              const x = a.x + 120,
                y = a.y + 30,
                z = pos(n, i);
              return (
                <path
                  key={n.id + i}
                  d={
                    "M" +
                    x +
                    " " +
                    y +
                    " C" +
                    (x + 100) +
                    " " +
                    y +
                    " " +
                    (n.x - 100) +
                    " " +
                    z +
                    " " +
                    n.x +
                    " " +
                    z
                  }
                  stroke="var(--accent)"
                  strokeWidth="2"
                  fill="none"
                />
              );
            }),
          )}
          {nodes.map((n) => (
            <g
              key={n.id}
              transform={"translate(" + n.x + " " + n.y + ")"}
              style={{ cursor: "pointer" }}
            >
              <rect
                width="120"
                height="60"
                rx="9"
                stroke={selected === n.id ? "var(--accent)" : "#7898c4"}
                fill="var(--pane)"
                onPointerDown={(e) => {
                  S(n.id);
                  const b = e.currentTarget.getBoundingClientRect();
                  drag.current = {
                    id: n.id,
                    x: e.clientX - b.left,
                    y: e.clientY - b.top,
                  };
                  e.currentTarget.setPointerCapture(e.pointerId);
                }}
              />
              <text
                x="60"
                y="24"
                pointerEvents="none"
                textAnchor="middle"
                fill="var(--text)"
              >
                {n.kind}
              </text>
              <text
                x="60"
                y="45"
                pointerEvents="none"
                textAnchor="middle"
                fill="var(--accent)"
              >
                {n.id}
              </text>
              {n.pins.map((src, i) => (
                <circle
                  key={i}
                  aria-label={n.id + " input " + i}
                  cy={pos(n, i) - n.y}
                  r="7"
                  fill={src ? "var(--accent)" : "#efa654"}
                  onClick={() => connect(n, i)}
                />
              ))}
              {n.kind !== "Output" && (
                <circle
                  aria-label={n.id + " output"}
                  cx="120"
                  cy="30"
                  r="7"
                  fill={wire === n.id ? "white" : "var(--accent)"}
                  onClick={() => {
                    W(wire === n.id ? "" : n.id);
                    M("");
                  }}
                />
              )}
            </g>
          ))}
        </svg>
      </div>
    </section>
  );
}
