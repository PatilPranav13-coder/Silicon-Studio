import { useState, useEffect, useRef, useMemo } from "react";
import {
  ZoomIn,
  ZoomOut,
  Maximize2,
  Download,
  ShieldCheck,
} from "lucide-react";
import { activeFiles } from "./Package";
import { checkFiles } from "./Signoff";
import type { Layout, Cell, Layer } from "./physicalModel";
const colors = [
  "#f4bb53",
  "#3ebaff",
  "#ef7397",
  "#50deac",
  "#b898ff",
  "#eaa454",
  "#51d8df",
  "#7db7ff",
  "#ffa8ed",
  "#bcdd57",
];
function metal(layer: Layer) {
  return Number(layer.name.match(/^met(?:al)?(\d+)$/)?.[1]) || 0;
}
function color(l: Layer) {
  return (
    colors[metal(l) - 1] || (/^via|mcon/.test(l.name) ? "#e5ebff" : "#8c9bbd")
  );
}
function initial(l: Layer) {
  return !!metal(l) || l.name === "li1" || /^via/.test(l.name);
}
export default function LayoutViewer({
  data,
  base,
}: {
  data: Layout;
  base: string;
}) {
  const [stage, set] = useState("final"),
    [zoom, Z] = useState(1),
    [pan, move] = useState([0, 0]),
    [selection, select] = useState<Cell>(),
    [query, Q] = useState(""),
    [tab, T] = useState("Report");
  const [visible, V] = useState<string[]>(() =>
    data.layers.filter(initial).map((l) => l.number),
  );
  const canvas = useRef<HTMLCanvasElement>(null),
    drag = useRef<number[]>([]),
    matrix = useRef([0, 0, 1]);
  const scene = data.stages[stage],
    { width: w, height: h } = scene;
  const layers = useMemo(
    () => [...data.layers].sort((a, b) => metal(a) - metal(b)),
    [data],
  );
  const paths = useMemo(
    () =>
      layers.map((layer) => {
        const batches: Path2D[] = [];
        let index = 0;
        for (const poly of layer.polygons) {
          if (index++ % 128 === 0) batches.push(new Path2D());
          const p = batches[batches.length - 1];
          p.moveTo(poly[0] * data.dbu, poly[1] * data.dbu);
          for (let i = 2; i < poly.length; i += 2)
            p.lineTo(poly[i] * data.dbu, poly[i + 1] * data.dbu);
          p.closePath();
        }
        return batches;
      }),
    [data],
  );
  function reset() {
    Z(1);
    move([0, 0]);
    select(undefined);
  }
  useEffect(() => {
    const c = canvas.current!,
      g = c.getContext("2d")!;
    const paint = () => {
      const W = c.clientWidth,
        H = c.clientHeight,
        d = Math.min(2, devicePixelRatio);
      if (!W || !H) return;
      c.width = W * d;
      c.height = H * d;
      const s = Math.min((W - 52) / w, (H - 52) / h) * zoom,
        ox = (W - w * s) / 2 + pan[0],
        oy = (H + h * s) / 2 + pan[1];
      matrix.current = [ox, oy, s];
      g.scale(d, d);
      g.translate(ox, oy);
      g.scale(s, -s);
      g.fillStyle = "#0a101c";
      g.fillRect(0, 0, w, h);
      g.lineWidth = 1 / s;
      g.strokeStyle = "#7e9db2";
      g.strokeRect(0, 0, w, h);
      if (stage === "final") {
        layers.forEach((l, i) => {
          if (visible.includes(l.number)) {
            g.fillStyle = color(l);
            g.globalAlpha = metal(l) === 1 ? 0.46 : 0.84;
            for (const path of paths[i]) g.fill(path);
          }
        });
        g.globalAlpha = 1;
        if (
          data.checks &&
          layers.some((l) => metal(l) === 5 && visible.includes(l.number))
        ) {
          for (const pad of data.checks.frame.pins) {
            g.save();
            g.translate(pad.x, pad.y);
            g.scale(1 / s, -1 / s);
            if (pad.side === "W" || pad.side === "E") g.rotate(-Math.PI / 2);
            g.font =
              "bold " + Math.min(12, Math.max(8, 24 * s)) + "px monospace";
            g.fillStyle = "#0a101c";
            g.textAlign = "center";
            g.textBaseline = "middle";
            g.fillText(pad.name, 0, 0, 60 * s);
            g.restore();
          }
        }
      } else {
        scene.rows.forEach(([x, y, width], i) => {
          g.fillStyle = i % 2 ? "#1d2a3a" : "#131f30";
          g.fillRect(x, y, width, (scene.rows[1]?.[1] || 0) - scene.rows[0][1]);
        });
        for (const [name, type, x, y, a, b] of scene.cells) {
          g.fillStyle = /clk|clock/i.test(name + type)
            ? "#efaa48"
            : /dff|dfxt|__df/i.test(type)
              ? "#c4a0fd"
              : /tap|phy_/i.test(name + type)
                ? "#607287"
                : /mux/i.test(type)
                  ? "#53dec2"
                  : "#4087c0";
          g.fillRect(x, y, a, b);
          g.strokeStyle = "#111c2c";
          g.lineWidth = 0.7 / s;
          g.strokeRect(x, y, a, b);
          if (a * s > 73) {
            g.save();
            g.translate(x + a / 2, y + b / 2);
            g.scale(1 / s, -1 / s);
            g.fillStyle = "#10151e";
            g.font = "10px monospace";
            g.textAlign = "center";
            g.fillText(type.split("__").pop()!, 0, 3, a * s - 3);
            g.restore();
          }
        }
        for (const [, x, y] of scene.pins) {
          g.fillStyle = "#ffb551";
          g.fillRect(x - 2 / s, y - 2 / s, 4 / s, 4 / s);
        }
      }
      if (selection) {
        g.strokeStyle = "#fff";
        g.lineWidth = 2 / s;
        g.strokeRect(selection[2], selection[3], selection[4], selection[5]);
      }
    };
    const observer = new ResizeObserver(paint);
    observer.observe(c);
    paint();
    return () => observer.disconnect();
  }, [scene, stage, visible, pan, zoom, selection, paths]);
  const a = data.stats;
  const checks = [
    ["Route violations", a.routeDRC],
    ["KLayout DRC", a.drc],
    ["Antenna nets", a.antenna],
  ];
  const issues =
    data.checks?.passed === false ||
    checks.some(([, n]) => n !== 0) ||
    a.setup < 0 ||
    a.hold < 0 ||
    (data.clocked && (a.setup == null || a.hold == null));
  return (
    <div className="layoutPane">
      <div className="layoutView">
        <div className="cbar">
          {Object.entries({
            floorplan: "Floorplan",
            placement: "Placement",
            clock: "Clock tree",
            final: "GDSII",
          }).map(([k, v]) => (
            <button
              className={stage === k ? "selected" : ""}
              key={k}
              onClick={() => {
                set(k);
                reset();
              }}
            >
              {v}
            </button>
          ))}
          {data.checks && stage === "final" && (
            <button
              onClick={() => {
                move([0, 0]);
                Z(Math.min(32, (0.8 * w) / data.stages.clock.width));
              }}
            >
              Core
            </button>
          )}
          <span className="grow" />
          <button
            title="Zoom out"
            onClick={() => {
              move(pan.map((a) => a / 2));
              Z(Math.max(1, zoom / 2));
            }}
          >
            <ZoomOut />
          </button>
          {zoom.toFixed(1)}×
          <button
            title="Zoom in"
            onClick={() => {
              if (zoom < 32) {
                move(pan.map((a) => a * 2));
                Z(zoom * 2);
              }
            }}
          >
            <ZoomIn />
          </button>
          <button title="Fit chip" onClick={reset}>
            <Maximize2 />
          </button>
        </div>
        <div className="paper">
          <canvas
            ref={canvas}
            aria-label="Physical layout"
            onWheel={(e) => {
              const z = Math.max(
                1,
                Math.min(32, zoom * (e.deltaY < 0 ? 1.25 : 0.8)),
              );
              const b = e.currentTarget.getBoundingClientRect();
              move(
                z === 1
                  ? [0, 0]
                  : [
                      e.clientX - b.left - b.width / 2,
                      e.clientY - b.top - b.height / 2,
                    ].map((v, i) => v - ((v - pan[i]) * z) / zoom),
              );
              Z(z);
            }}
            onPointerDown={(e) => {
              drag.current = [e.clientX, e.clientY, ...pan];
              e.currentTarget.setPointerCapture(e.pointerId);
            }}
            onPointerMove={(e) => {
              if (e.buttons && drag.current.length) {
                const [x, y, dx, dy] = drag.current;
                move([dx + e.clientX - x, dy + e.clientY - y]);
              }
            }}
            onPointerUp={(e) => {
              const [x, y] = drag.current;
              drag.current = [];
              if (Math.hypot(e.clientX - x, e.clientY - y) > 4) return;
              const b = e.currentTarget.getBoundingClientRect(),
                [ox, oy, s] = matrix.current,
                X = (e.clientX - b.left - ox) / s,
                Y = (oy - e.clientY + b.top) / s;
              select(
                scene.cells.find(
                  ([, , l, t, w, h]) =>
                    X >= l && X <= l + w && Y >= t && Y <= t + h,
                ),
              );
            }}
          />
        </div>
        <div className="cbar">
          <b>{data.top}</b> · {data.platform} · {w} × {h} µm{" "}
          <span className="grow" />
          {selection
            ? selection[0] + " · " + selection[1]
            : stage === "floorplan"
              ? scene.pins.length + " pins · " + scene.rows.length + " rows"
              : "Click a cell to inspect"}
        </div>
      </div>
      <section className="rail">
        <div className="cbar">
          {["Report", "Layers", "Cells"].map((t) => (
            <button
              key={t}
              className={tab === t ? "selected" : ""}
              onClick={() => T(t)}
            >
              {t}
            </button>
          ))}
        </div>
        {tab === "Report" ? (
          <>
            <h3 style={{ color: issues ? "orange" : "var(--accent)" }}>
              <ShieldCheck />
              {issues ? "Review checks" : "Checks clear"}
            </h3>
            {checks.map(([label, n]) => (
              <div className="fact" key={label}>
                {label}
                <b>{n ?? "—"}</b>
              </div>
            ))}
            <div className="fact">
              VDD / VSS<b>Connected</b>
            </div>
            {data.checks && (
              <>
                <div className="fact">
                  {data.checks.active ? "Core Magic DRC" : "Magic DRC"}
                  <b>{data.checks.magic}</b>
                </div>
                <div className="fact">
                  {data.checks.active ? "Core Netgen LVS" : "Netgen LVS"}
                  <b>{data.checks.lvs.passed ? "Match" : "Mismatch"}</b>
                </div>
                <div className="fact">
                  Bond pads<b>{data.checks.frame.pins.length}</b>
                </div>
                <div className="fact">
                  Timing corners
                  <b>
                    {
                      Object.values(data.checks.corners).filter((c) => c.passed)
                        .length
                    }{" "}
                    / {Object.keys(data.checks.corners).length}
                  </b>
                </div>
              </>
            )}
            <h3>
              {data.checks ? "Worst corner · core routing" : "Post-route"}
            </h3>
            {Object.entries({
              "Setup slack": a.setup == null ? "—" : a.setup + " ns",
              "Hold slack": a.hold == null ? "—" : a.hold + " ns",
              "Wire length": a.wire + " µm",
              Vias: a.vias,
              "Clock buffers": a.buffers ?? "—",
              Utilization: a.util + "%",
              "GDS cells": data.hierarchy.length,
            }).map(([label, n]) => (
              <div className="fact" key={label}>
                {label}
                <b>{n}</b>
              </div>
            ))}
            {!!data.congestion.length && (
              <details>
                <summary>Routing demand</summary>
                {data.congestion.map(({ layer, usage, overflow }) => (
                  <div
                    className="fact"
                    key={layer}
                    title={overflow + " units of overflow"}
                  >
                    {layer}
                    <meter min="0" max="100" value={Number(usage)} />
                    <b>{usage}%</b>
                  </div>
                ))}
                <p>Global routing use by layer. Hover for overflow.</p>
              </details>
            )}
            <h3>Artifacts</h3>
            {[
              "final.gds",
              ...(data.checks ? checkFiles : []),
              ...(data.checks?.active ? activeFiles : []),
              "source.json",
              "run.json",
              "synth.log",
              "verification.log",
              "routing.drc",
              "antenna.rpt",
              "mapped.v",
              "final.def",
              "final.spef",
              "checks.lyrdb",
              "physical.log",
              "routed.v",
              "constraints.sdc",
              "floorplan.def",
              "placement.def",
              "clock.def",
              "config.json",
            ].map((f) => (
              <a key={f} href={base + f} download>
                <Download />
                {f}
              </a>
            ))}
            <p>
              {data.checks
                ? "Open PDK checks only. See Signoff for limitations."
                : "Block-level checks only. LVS and foundry signoff are pending."}
            </p>
          </>
        ) : tab === "Layers" ? (
          <>
            <button
              onClick={() => {
                set("final");
                V(layers.filter(initial).map((l) => l.number));
              }}
            >
              Routing layers
            </button>
            <button onClick={() => V([])}>Hide all</button>
            {layers.map((l) => (
              <label key={l.number} className="fact">
                <input
                  type="checkbox"
                  checked={visible.includes(l.number)}
                  onChange={() => {
                    set("final");
                    V(
                      visible.includes(l.number)
                        ? visible.filter((x) => x !== l.number)
                        : [...visible, l.number],
                    );
                  }}
                />
                <span style={{ color: color(l) }}>■ {l.name}</span>
                <b>{l.number}</b>
              </label>
            ))}
            {layers.some((l) => l.omitted) && (
              <p>Preview geometry capped. Download GDSII for all shapes.</p>
            )}
          </>
        ) : (
          <>
            <label>
              Instance or master
              <input value={query} onChange={(e) => Q(e.target.value)} />
            </label>
            {selection && (
              <p>
                {selection[0]} · {selection[1]}
                <br />
                {selection.slice(2, 4).join(", ")} µm
                <br />
                {selection.slice(4).join(" × ")} µm
              </p>
            )}
            <h3>{scene.cells.length} instances</h3>
            {scene.cells
              .filter((c) =>
                (c[0] + c[1]).toLowerCase().includes(query.toLowerCase()),
              )
              .map((c) => (
                <button
                  key={c[0]}
                  onClick={() => {
                    select(c);
                    const node = canvas.current!,
                      s =
                        Math.min(
                          (node.clientWidth - 52) / w,
                          (node.clientHeight - 52) / h,
                        ) * 8;
                    move([
                      (w / 2 - c[2] - c[4] / 2) * s,
                      (c[3] + c[5] / 2 - h / 2) * s,
                    ]);
                    Z(8);
                  }}
                >
                  {c[0]} · {c[1]}
                </button>
              ))}
          </>
        )}
      </section>
    </div>
  );
}
