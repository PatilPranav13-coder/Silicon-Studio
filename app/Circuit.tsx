import { useState, useMemo, useEffect, useRef } from "react";
import ELK from "elkjs/lib/elk-api";
import { counts, graph, Result } from "./analysis";
import { ZoomIn, ZoomOut, Maximize2 } from "lucide-react";

export default function Circuit({
  result,
  stale,
}: {
  result: Result;
  stale: boolean;
}) {
  const { rtl, gates, top } = result;
  const [level, L] = useState(rtl ? "RTL" : "Gates"),
    [path, H] = useState([{ name: top, instance: top }]),
    [selected, S] = useState(""),
    [zoom, Z] = useState(0),
    [drawing, A] = useState<any>(),
    [error, E] = useState("");
  const view = useRef<HTMLDivElement>(null);
  const current = path[path.length - 1].name;
  const design = level === "RTL" && rtl ? rtl : gates;
  const model = useMemo(() => graph(design, current), [design, current]);
  const stats = useMemo(() => counts(gates, current), [gates, current]);
  const layout = drawing?.model === model ? drawing.l : undefined;
  const active = model.nodes.find((n) => n.id === selected);
  const children = model.nodes.filter((n) => n.child);
  useEffect(() => {
    A(undefined);
    S("");
    Z(0);
    E("");
    if (model.nodes.length > 800 || model.edges.length > 2400) {
      E(
        "This module exceeds the drawing limit. Select RTL or a smaller instance.",
      );
      return;
    }
    const elk = new ELK({ workerUrl: "/elk-worker.min.js" });
    let cancelled = false;
    elk
      .layout({
        id: "root",
        layoutOptions: {
          "elk.algorithm": "layered",
          "elk.direction": "RIGHT",
          "elk.edgeRouting": "ORTHOGONAL",
          "elk.spacing.nodeNode": "22",
          "elk.layered.spacing.nodeNodeBetweenLayers": "60",
          "elk.padding": "[top=32,left=32,bottom=32,right=32]",
        },
        children: model.nodes.map((n) => ({
          id: n.id,
          width: n.kind === "module" ? 156 : 120,
          height: 54,
        })),
        edges: model.edges.map(({ id, sources, targets }) => ({
          id,
          sources,
          targets,
        })),
      })
      .then((l) => {
        if (!cancelled) A({ model, l });
      })
      .catch((e) => {
        if (!cancelled) E(String(e));
      });
    return () => {
      cancelled = true;
      elk.terminateWorker();
    };
  }, [model]);
  const scale =
    zoom ||
    (layout
      ? Math.min(
          1.4,
          (view.current?.clientWidth || 700) / layout.width,
          (view.current?.clientHeight || 450) / layout.height,
        )
      : 1);
  function enter(instance: string, name: string) {
    H([...path, { instance, name }]);
  }
  function mode(m: string) {
    L(m);
    if (!Object.hasOwn((m === "RTL" ? rtl! : gates).modules, current))
      H(path.slice(0, 1));
  }
  const drag = useRef<number[]>([]);
  return (
    <div className="circuit">
      <div className="cbar">
        {(rtl ? ["RTL", "Gates"] : ["Gates"]).map((m) => (
          <button
            key={m}
            className={level === m ? "selected" : ""}
            onClick={() => mode(m)}
          >
            {m}
          </button>
        ))}
        {path.map((p, i) => (
          <button key={i} onClick={() => H(path.slice(0, i + 1))}>
            {i ? "› " : ""}
            {p.instance}
          </button>
        ))}
        <span className="grow" />
        <button title="Zoom out" onClick={() => Z(Math.max(0.02, scale / 1.3))}>
          <ZoomOut />
        </button>
        {Math.round(scale * 100)}%
        <button title="Zoom in" onClick={() => Z(Math.min(4, scale * 1.3))}>
          <ZoomIn />
        </button>
        <button
          title="Fit diagram"
          onClick={() => {
            Z(0);
            view.current?.scrollTo(0, 0);
          }}
        >
          <Maximize2 />
        </button>
      </div>
      {stale && (
        <p style={{ color: "orange" }}>Earlier synthesis · design changed</p>
      )}
      <div
        className="plot"
        ref={view}
        onPointerDown={(e) => {
          if ((e.target as Element).closest("g")) return;
          drag.current = [
            e.clientX,
            e.clientY,
            e.currentTarget.scrollLeft,
            e.currentTarget.scrollTop,
          ];
          e.currentTarget.setPointerCapture(e.pointerId);
        }}
        onPointerMove={(e) => {
          if (drag.current.length && e.buttons) {
            const [x, y, l, t] = drag.current;
            e.currentTarget.scrollTo(l + x - e.clientX, t + y - e.clientY);
          }
        }}
        onPointerUp={() => (drag.current = [])}
      >
        {!layout ? (
          <p>{error || "Routing connections…"}</p>
        ) : (
          <svg
            aria-label="Circuit diagram"
            width={layout.width * scale}
            height={layout.height * scale}
            viewBox={"0 0 " + layout.width + " " + layout.height}
          >
            <defs>
              <marker
                id="tip"
                markerWidth="6"
                markerHeight="6"
                refX="6"
                refY="3"
                orient="auto"
              >
                <path d="M0 0L6 3L0 6Z" fill="#799ab6" />
              </marker>
            </defs>
            {layout.edges.map((edge: any, i: number) => {
              const link = model.edges[i];
              const hit =
                link.sources.includes(selected) ||
                link.targets.includes(selected);
              return edge.sections?.map((s: any, j: number) => (
                <polyline
                  key={i + "-" + j}
                  points={[s.startPoint, ...(s.bendPoints || []), s.endPoint]
                    .map((p) => p.x + "," + p.y)
                    .join(" ")}
                  fill="none"
                  stroke={hit ? "var(--accent)" : "#799ab6"}
                  strokeWidth={hit ? 3 : link.bits.length > 1 ? 2.4 : 1.4}
                  opacity={selected && !hit ? 0.18 : 1}
                  markerEnd="url(#tip)"
                >
                  <title>{link.bits.join("\n")}</title>
                </polyline>
              ));
            })}
            {layout.children.map((box: any, i: number) => {
              const n = model.nodes[i],
                color =
                  n.kind === "module"
                    ? "#bd93ff"
                    : n.kind === "register"
                      ? "#edb460"
                      : n.kind === "logic"
                        ? "#729fee"
                        : "var(--accent)";
              return (
                <g
                  key={n.id}
                  transform={"translate(" + box.x + " " + box.y + ")"}
                  onClick={() => S(n.id)}
                  onDoubleClick={() => n.child && enter(n.label, n.child)}
                  style={{ cursor: "pointer" }}
                >
                  <title>{n.detail + "\n" + n.pins.join("\n")}</title>
                  <rect
                    width={box.width}
                    height={box.height}
                    rx={n.kind === "input" || n.kind === "output" ? 25 : 6}
                    fill={selected === n.id ? "var(--sel)" : "var(--pane)"}
                    stroke={color}
                    strokeWidth={selected === n.id ? 3 : 1.6}
                  />
                  <text
                    x={box.width / 2}
                    y="23"
                    textAnchor="middle"
                    fill="var(--text)"
                    fontSize="14"
                    fontWeight="bold"
                  >
                    {n.label.slice(0, 16)}
                  </text>
                  <text
                    x={box.width / 2}
                    y="41"
                    fontSize="11"
                    textAnchor="middle"
                    fill={color}
                  >
                    {(
                      n.child ||
                      (["input", "output"].includes(n.kind) ? n.detail : n.kind)
                    ).slice(0, 19)}
                  </text>
                </g>
              );
            })}
          </svg>
        )}
      </div>
      <div className="cbar">
        {model.nodes.length} nodes · {model.edges.length} bundles
        <span className="grow" />
        Drag to pan · Click to inspect
      </div>
      <section className="report">
        <h3>Synthesis · {current}</h3>
        <p>
          <b>{stats.total}</b> generic cells &nbsp; · &nbsp;{" "}
          <b>{stats.storage}</b> storage cells
        </p>
        {active && (
          <>
            <h3>Selection</h3>
            <p>
              {active.label} · {active.detail}
            </p>
            {active.child && (
              <button onClick={() => enter(active.label, active.child)}>
                Enter {active.child} →
              </button>
            )}
            {active.pins.map((s, i) => (
              <p key={i}>{s}</p>
            ))}
          </>
        )}
        {children.length > 0 && (
          <>
            <h3>Instances</h3>
            {children.map((n) => (
              <button key={n.id} onClick={() => enter(n.label, n.child)}>
                {n.label} · {n.child} →
              </button>
            ))}
          </>
        )}
        <h3>Cell breakdown</h3>
        {stats.rows.map(([k, v]) => (
          <div className="mix" key={k}>
            <span>{k.replace(/^\$_|_$/g, "")}</span>
            <b>{v}</b>
            <i style={{ width: (100 * v) / stats.rows[0][1] + "%" }} />
          </div>
        ))}
        <button
          onClick={() => {
            const a = document.createElement("a");
            a.download = current + "-cells.csv";
            a.href = URL.createObjectURL(
              new Blob([
                "Cell,Count\n" +
                  stats.rows.map(([k, n]) => k + "," + n).join("\n"),
              ]),
            );
            a.click();
            setTimeout(() => URL.revokeObjectURL(a.href), 1000);
          }}
        >
          Export counts
        </button>
        <p>
          Includes nested instances. Generic logic has no calibrated area, power
          or timing.
        </p>
      </section>
    </div>
  );
}
