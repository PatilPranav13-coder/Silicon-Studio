import { useState, useEffect, useRef, useMemo } from "react";
import {
  ZoomIn,
  ZoomOut,
  Maximize2,
  Download,
  Layers,
  RotateCw,
  ShieldCheck,
} from "lucide-react";
import { bench, inferPorts, vectors } from "./bench";
import PackageView, { activeFiles } from "./Package";
import Signoff, { Checks, checkFiles } from "./Signoff";
export const defaults = {
  signoff: false,
  tapeout: false,
  activity: 0.1,
  dropLimit: 5,
  padPF: 0.28,
  pdk: "nangate45",
  clocked: true,
  utilization: 35,
  density: 60,
  margin: 4,
  width: 0,
  height: 0,
  aspect: 1,
};
export type Settings = typeof defaults;
type Layer = {
  name: string;
  number: string;
  polygons: number[][];
  omitted: boolean;
};
type Cell = [string, string, number, number, number, number];
type Stage = {
  rows: number[][];
  pins: [string, number, number][];
  cells: Cell[];
  width: number;
  height: number;
};
export type Layout = {
  checks?: Checks;
  platform: string;
  revision: string;
  top: string;
  dbu: number;
  stages: Record<string, Stage>;
  stats: Record<string, number>;
  clocked: boolean;
  congestion: { layer: string; usage: string; overflow: string }[];
  hierarchy: string[];
  layers: Layer[];
  job: string;
  signature: string;
};
export function revision(p: any) {
  return JSON.stringify([
    p.top,
    Object.entries(p.files).filter(([f]) => !p.tests.includes(f)),
    p.period ?? 10,
    p.clock ?? "clk",
    { ...defaults, ...p.physical },
  ]);
}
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
function Viewer({ data, base }: { data: Layout; base: string }) {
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
export function Physical({
  project,
  change,
  info,
  refresh,
  run,
  busy,
  status,
  layout,
  id,
}: {
  project: any;
  change: (v: any) => void;
  info: any;
  refresh: () => Promise<void>;
  run: (action: string) => void;
  busy: boolean;
  status: string;
  layout?: Layout;
  id: string;
}) {
  const [page, P] = useState(layout ? "Layout" : "Setup"),
    [managing, manager] = useState(false),
    [msg, M] = useState("");
  const settings = { ...defaults, ...project.physical } as Settings;
  useEffect(() => {
    if (layout) P("Layout");
  }, [layout?.job]);
  const current = info.kits.find((k: any) => k.key === settings.pdk);
  const url = "/api/download/" + id + "/" + layout?.job + "/";
  const invalid =
    !settings.width && !settings.height
      ? settings.density < settings.utilization + 5
      : Math.min(settings.width, settings.height) < (current?.minimum ?? 0);
  const configure = (v: Partial<Settings>) => {
    const updated = { ...settings, ...v };
    if (updated.pdk !== "sky130hd" || !updated.clocked) updated.signoff = false;
    if (!updated.signoff) updated.tapeout = false;
    change({ physical: updated });
  };
  async function manage(key: string, op: string) {
    try {
      manager(true);
      M(
        op === "install"
          ? "Installing verified technology files…"
          : "Checking files…",
      );
      const r = await fetch("/api/technology/" + key + "/" + op, {
        method: "POST",
      });
      const data = await r.json();
      await refresh();
      M(
        r.ok
          ? data.valid
            ? "Files verified · " + key
            : "Check missing files · " + key
          : data.detail,
      );
    } catch (e) {
      M(String(e));
    } finally {
      manager(false);
    }
  }
  const field = (
    k: keyof Settings,
    label: string,
    min: number,
    max: number,
  ) => (
    <label>
      {label}
      <input
        type="number"
        min={min}
        max={max}
        step={
          ["padPF", "activity", "dropLimit"].includes(k)
            ? 0.01
            : k === "aspect"
              ? 0.1
              : 1
        }
        value={Number(settings[k])}
        onChange={(e) => configure({ [k]: +e.target.value })}
      />
    </label>
  );
  return (
    <div className="physical">
      <div className="cbar">
        <Layers />
        {[
          "Setup",
          "PDKs",
          "Layout",
          ...(layout?.checks ? ["Signoff"] : []),
          ...(layout?.checks?.active ? ["Package"] : []),
        ].map((name) => (
          <button
            key={name}
            disabled={name === "Layout" && !layout}
            className={page === name ? "selected" : ""}
            onClick={() => P(name)}
          >
            {name}
          </button>
        ))}
        <span className="grow" />
        {busy && status}
        {layout && (page === "Layout" || page === "Signoff") ? (
          <a href={url + "final.gds"} download>
            <Download />
            Export GDSII
          </a>
        ) : null}
        <button
          className="primary"
          disabled={
            busy ||
            !current?.active ||
            !current?.valid ||
            invalid ||
            (settings.signoff
              ? settings.tapeout
                ? !info.tapeout ||
                  settings.activity < 0.01 ||
                  settings.activity > 2 ||
                  settings.dropLimit < 0.01 ||
                  settings.dropLimit > 15
                : !info.signoff || settings.padPF < 0.05 || settings.padPF > 2
              : !info.router)
          }
          onClick={() => run("Physical")}
        >
          {settings.signoff ? "Build and verify" : "Build layout"}
        </button>
      </div>
      {page === "Setup" ? (
        <div className="configuration">
          <h3>Implementation · {project.top}</h3>
          <label>
            Process and cell library
            <select
              value={settings.pdk}
              onChange={(e) => configure({ pdk: e.target.value })}
            >
              {!current && (
                <option value={settings.pdk}>
                  Unavailable · {settings.pdk}
                </option>
              )}
              {info.kits.map((k: any) => (
                <option key={k.key} value={k.key}>
                  {k.label} · {k.corner}
                </option>
              ))}
            </select>
          </label>
          {!info.router && <p>Missing physical worker. See DEVELOPMENT.md.</p>}
          {(!current?.active || !current?.valid) && (
            <p>Open PDKs to validate and enable this library.</p>
          )}
          {settings.pdk === "sky130hd" && (
            <section className="signSetting">
              <label>
                <input
                  type="checkbox"
                  disabled={!settings.clocked}
                  checked={settings.signoff}
                  onChange={(e) => configure({ signoff: e.target.checked })}
                />{" "}
                SKY130A pad frame and signoff checks
              </label>
              <p>
                Run layout checks, transistor LVS and timing analysis on a
                single-clock design.
              </p>
              {settings.signoff && (
                <>
                  <label>
                    <input
                      type="checkbox"
                      checked={settings.tapeout}
                      onChange={(e) => configure({ tapeout: e.target.checked })}
                    />{" "}
                    Active GPIO, ESD clamps and QFN48
                  </label>
                  {settings.tapeout ? (
                    <>
                      <p>
                        Up to 36 digital signals and 12 power bonds. Extract
                        three RC corners, check nine timing cases and analyze
                        static supply loss. Transistor LVS covers the core. The
                        assembled die requires release review.
                      </p>
                      <div className="fields">
                        {field(
                          "activity",
                          "Input transitions / cycle",
                          0.01,
                          2,
                        )}
                        {field("dropLimit", "DC loss budget (%)", 0.01, 15)}
                      </div>
                      {!info.tapeout && (
                        <p className="warning">
                          Install the active I/O worker with bash
                          scripts/install-tapeout.sh
                        </p>
                      )}
                    </>
                  ) : (
                    <>
                      {field(
                        "padPF",
                        "Assumed capacitance per pad (pF)",
                        0.05,
                        2,
                      )}
                      <p>
                        Up to 96 bare signal pads with three timing corners.
                        Bare pads require separate ESD protection and electrical
                        qualification.
                      </p>
                    </>
                  )}
                </>
              )}
              {!info.signoff && (
                <p>
                  Install the local signoff worker with bash
                  scripts/install-signoff.sh
                </p>
              )}
            </section>
          )}
          <h3>Floorplan</h3>
          <div className="fields">
            {field("utilization", "Target utilization (%)", 10, 70)}
            {field("density", "Placement density (%)", 25, 90)}
            {field("aspect", "Width / height", 0.5, 2)}
            {field("margin", "Core margin (µm)", 2, 50)}
            {field("width", "Fixed core width (µm)", 0, 500)}
            {field("height", "Fixed core height (µm)", 0, 500)}
          </div>
          <p>
            Leave both fixed dimensions at zero for automatic sizing. Minimum
            core side for the power grid is {current?.minimum ?? "—"} µm. Fixed
            sizes override utilization and aspect ratio.
          </p>
          {invalid && (
            <p style={{ color: "orange" }}>
              Check the minimum core size or set density at least five points
              above utilization.
            </p>
          )}
          <h3>Constraints</h3>
          <label>
            <input
              type="checkbox"
              checked={settings.clocked}
              onChange={() => configure({ clocked: !settings.clocked })}
            />{" "}
            Build clock tree
          </label>
          {settings.clocked && (
            <div className="fields">
              <label>
                Clock input
                <input
                  value={project.clock ?? "clk"}
                  onChange={(e) => change({ clock: e.target.value })}
                />
              </label>
              <label>
                Period (ns)
                <input
                  type="number"
                  min=".01"
                  step="any"
                  value={project.period ?? 10}
                  onChange={(e) => change({ period: +e.target.value })}
                />
              </label>
            </div>
          )}
          <p>
            Yosys maps the design. OpenROAD places and routes it. KLayout merges
            the cell GDS files and runs the selected rule deck. Check the final
            report before using the layout.
          </p>
        </div>
      ) : page === "PDKs" ? (
        <div className="configuration">
          <h3>Technology registry</h3>
          <p>
            {msg ||
              "Registration applies to this local workspace. Existing results remain available."}
          </p>
          {info.kits.map((k: any) => (
            <section key={k.key}>
              <h3>
                {k.label} · {k.node} nm
              </h3>
              <p>
                {k.key} · {k.corner} · {k.revision.slice(0, 10)} ·{" "}
                {k.valid ? (k.active ? "Active" : "Disabled") : "Incomplete"}
              </p>
              <p>
                {k.key === "sky130hd"
                  ? "Experimental open PDK"
                  : k.key === "nangate45"
                    ? "Educational library"
                    : "Local profile"}{" "}
                · Site {k.site} · {k.MIN_ROUTING_LAYER} to {k.MAX_ROUTING_LAYER}
              </p>
              <div className="cbar">
                <button
                  disabled={busy || managing}
                  onClick={() => manage(k.key, "validate")}
                >
                  <RotateCw />
                  Validate
                </button>
                <button
                  disabled={busy || managing || !k.valid}
                  onClick={() => manage(k.key, k.active ? "disable" : "enable")}
                >
                  {k.active ? "Disable" : "Enable"}
                </button>
                {!k.valid && k.builtin && (
                  <button
                    disabled={busy || managing}
                    onClick={() => manage(k.key, "install")}
                  >
                    Install / repair
                  </button>
                )}
                <button
                  disabled={busy || !k.active || !k.valid}
                  onClick={() => {
                    configure({ pdk: k.key });
                    P("Setup");
                  }}
                >
                  Use in project
                </button>
              </div>
              {!!k.incompatible?.length && (
                <p>
                  Missing sites, layers or cells · {k.incompatible.join(", ")}
                </p>
              )}
              {k.layers && (
                <details>
                  <summary>
                    Metal stack and layers ({k.layers.length}) · {k.macros} cell
                    definitions
                  </summary>
                  {k.layers.map((l: any) => (
                    <div className="fact" key={l.name}>
                      <span>{l.name}</span> {l.TYPE} {l.DIRECTION}
                      <b>
                        {l.PITCH ? "Pitch " + l.PITCH + " µm" : ""}{" "}
                        {l.WIDTH ? " · width " + l.WIDTH + " µm" : ""}
                      </b>
                    </div>
                  ))}
                </details>
              )}
              {!k.valid && (
                <p>
                  Administrator install command{" "}
                  <code>
                    python pdks.py install {k.key}
                    {k.builtin ? "" : " --from-directory /path/to/kit"}
                  </code>
                </p>
              )}
              <details>
                <summary>
                  Library, rule and technology files ({k.files.length})
                </summary>
                {k.files.map((f: any) => (
                  <div key={f.name} title={f.sha256} className="fact">
                    {f.source}
                    <b>{f.state}</b>
                  </div>
                ))}
              </details>
            </section>
          ))}
        </div>
      ) : (
        layout && (
          <>
            {layout.signature !== revision(project) && (
              <div className="warning">
                Earlier layout · sources or physical settings have changed
              </div>
            )}
            {page === "Package" && layout.checks?.active ? (
              <PackageView checks={layout.checks} base={url} />
            ) : page === "Signoff" && layout.checks ? (
              <Signoff checks={layout.checks} base={url} />
            ) : (
              <Viewer key={layout.job} data={layout} base={url} />
            )}
          </>
        )
      )}
    </div>
  );
}

export function Sandbox({
  project,
  change,
  run,
  busy,
  available,
  layout,
  status,
}: {
  project: any;
  change: (v: any) => void;
  run: (a: string, gateId?: string) => void;
  layout?: Layout;
  busy: boolean;
  available: string;
  status: string;
}) {
  const scratch = !!project.sandbox;
  const [table, showTable] = useState(false);
  const [rows, edit] = useState<Record<string, string>[]>([{}, {}]);
  const ports = inferPorts(project.top, project.files);
  const clock = project.clock || "clk";
  const autoClock = ports.some(
    (p) => p.input && p.name === clock && p.width === 1,
  );
  const fields = ports.filter((p) => !(autoClock && p.name === clock));
  const code = vectors(project.top, project.files, clock, rows);
  return (
    <div className="physical">
      <div className="cbar">
        <ShieldCheck />
        Icarus Verilog · isolated test
        <span className="grow" />
        {busy ? status : ""}
        {layout && (
          <button
            disabled={
              busy ||
              !available ||
              table ||
              layout.signature !== revision(project) ||
              (scratch ? !project.sandbox.trim() : !project.tests.length)
            }
            title="Simulate the selected routed netlist with zero-delay Liberty models"
            onClick={() => run("Sandbox", layout.job)}
          >
            Test routed gates
          </button>
        )}
        <button
          className="primary"
          disabled={
            table ||
            busy ||
            !available ||
            (scratch ? !project.sandbox.trim() : !project.tests.length)
          }
          onClick={() => run("Sandbox")}
        >
          Run sandbox
        </button>
      </div>
      <div className="configuration">
        <h3>Test {project.top}</h3>
        {layout && (
          <p>
            Run sandbox tests the RTL.{" "}
            {layout.signature === revision(project)
              ? "Test routed gates uses " +
                layout.platform +
                " · " +
                layout.job.slice(0, 6) +
                (layout.checks?.active
                  ? " with functional GPIO models and ideal supplies."
                  : " with zero delay.")
              : "Rebuild after edits or match the selected layout to test routed gates."}
          </p>
        )}
        <p>
          Network disabled · read-only container · 32 MiB temporary disk · 8 CPU
          seconds per process · 30 s timeout
          {layout?.checks?.active && " (60 s for the GPIO gate test)"}
        </p>
        {!available && (
          <p>
            Docker simulation image missing. See DEVELOPMENT.md. Sandbox will
            not fall back to host execution.
          </p>
        )}
        <div className="cbar">
          <button
            className={!scratch && !table ? "selected" : ""}
            onClick={() => {
              if (
                !scratch ||
                confirm(
                  "Clear the temporary bench and switch to project files?",
                )
              ) {
                showTable(false);
                change({ sandbox: "" });
              }
            }}
          >
            Project testbench
          </button>
          <button
            className={scratch && !table ? "selected" : ""}
            onClick={() => {
              showTable(false);
              if (!scratch)
                change({
                  sandbox: bench(
                    "studio_tb",
                    project.top,
                    project.files,
                    clock,
                  ),
                });
            }}
          >
            Scratch testbench
          </button>
          {fields.length > 0 && (
            <button
              className={table ? "selected" : ""}
              onClick={() => showTable(true)}
            >
              Test vectors
            </button>
          )}
        </div>
        {table ? (
          <>
            <p>
              Enter hexadecimal values, one row per{" "}
              {autoClock ? "10 ns clock cycle on " + clock : "10 ns interval"}.
              Blank inputs hold their previous value, starting at zero. Leave
              expected outputs blank to skip a check.
            </p>
            <div style={{ overflowX: "auto" }}>
              <table className="vectors">
                <thead>
                  <tr>
                    <th>Step</th>
                    {fields.map((p) => (
                      <th key={p.name}>
                        {p.input ? "Drive" : "Expect"} {p.name} · {p.width}b
                      </th>
                    ))}
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {rows.map((row, i) => (
                    <tr key={i}>
                      <td>{i + 1}</td>
                      {fields.map((p) => (
                        <td key={p.name}>
                          <input
                            aria-label={p.name + " step " + (i + 1)}
                            value={row[p.name] ?? ""}
                            maxLength={Math.ceil(p.width / 4)}
                            placeholder={p.input ? (i ? "hold" : "0") : "skip"}
                            onChange={(e) =>
                              edit(
                                rows.map((r, j) =>
                                  i === j
                                    ? { ...r, [p.name]: e.target.value }
                                    : r,
                                ),
                              )
                            }
                          />
                        </td>
                      ))}
                      <td>
                        <button
                          disabled={rows.length === 1}
                          onClick={() => edit(rows.filter((_, j) => j !== i))}
                        >
                          Remove
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="cbar">
              <button
                disabled={rows.length >= 64}
                onClick={() => edit([...rows, {}])}
              >
                Add step
              </button>
              <button
                className="primary"
                disabled={!code || busy}
                onClick={() => {
                  if (
                    scratch &&
                    code !== project.sandbox &&
                    !confirm(
                      "Replace the scratch testbench with these vectors?",
                    )
                  )
                    return;
                  change({ sandbox: code });
                  showTable(false);
                }}
              >
                Generate scratch bench
              </button>
            </div>
            <p>
              {code
                ? "Generate the bench to save your steps as Verilog, then run it. The editable table lasts until you leave Sandbox."
                : "Use hexadecimal values that fit each port width and keep the bench under 64,000 characters."}
            </p>
          </>
        ) : scratch ? (
          <>
            <p>
              Edit the studio_tb module below. This draft is saved separately
              from the design files. Use $fatal for failed checks and $finish to
              stop.
            </p>
            <textarea
              aria-label="Scratch testbench"
              spellCheck={false}
              value={project.sandbox}
              onChange={(e) => change({ sandbox: e.target.value || " " })}
            />
          </>
        ) : (
          <>
            <p>
              {project.tests.length
                ? "Runs " + project.bench + " using " + project.tests.join(", ")
                : "Select Scratch testbench to generate a starter from simple ANSI ports."}
            </p>
            <p>
              Use $dumpfile("trace.vcd") and $dumpvars to capture signals.
              Inspect results below under Waveforms and Console. A clean exit
              only confirms checks your testbench actually performs.
            </p>
          </>
        )}
      </div>
    </div>
  );
}
