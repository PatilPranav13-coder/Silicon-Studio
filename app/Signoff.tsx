import { useState } from "react";
import { Analysis, Active, activeFiles } from "./Package";
import { Download, ShieldCheck } from "lucide-react";
export type BondPad = {
  pin?: number;
  master?: string;
  name: string;
  direction: "INPUT" | "OUTPUT" | "INOUT";
  side: string;
  metal: number;
  x: number;
  y: number;
  length: number;
  pF: number;
  ohm: number;
};
type Corner = {
  rc?: string;
  setup: number;
  hold: number;
  setupTns: number;
  holdTns: number;
  violations: number;
  unloaded: number;
  missing: string[];
  partial: number;
  warnings: string[];
  passed: boolean;
  library: string;
};
type IOOrigin = {
  explained: boolean;
  matched: number;
  transformed: number;
  fullOnly: number;
  libraryOnly: number;
  masters: number;
  changedMasters: string[];
  branches: Record<
    string,
    {
      narrow: number;
      wideToNarrow: number;
      wide: number;
      unsplitMinimumClear: boolean;
    }
  >;
};

export type Checks = {
  ioOrigin?: IOOrigin;
  passed: boolean;
  padPF: number | null;
  active?: Active;
  magic: number;
  revision: string;
  sha256: string;
  links: string[];
  routing: {
    drc: number;
    routeDRC: number;
    antenna: number;
    powerGrid: boolean;
  };
  frame: { pins: BondPad[]; size: number; master: string };
  lvs: {
    passed: boolean;
    ports: number;
    nets: number[];
    instances: number[];
    floating: string[];
    cells: number;
  };
  corners: Record<string, Corner>;
};
const cornerNames: Record<string, string> = {
  slow: "SS · 1.60 V · 100 °C",
  typical: "TT · 1.80 V · 25 °C",
  fast: "FF · 1.95 V · −40 °C",
};
export const checkFiles = [
  "signoff.json",
  "pinout.csv",
  "core.gds",
  "chip.sdc",
  "chip.spef",
  "slow.rpt",
  "typical.rpt",
  "fast.rpt",
  "lvs.out",
  "lvs.json",
  "schematic.cdl",
  "extracted.spice",
  "netgen.log",
  "magic.log",
  "timing.tcl",
  "magic_check.tcl",
  "pins.tcl",
];
export default function Signoff({
  checks: c,
  base,
}: {
  checks: Checks;
  base: string;
}) {
  const a = c.active;
  const l = c.lvs;
  const pads = c.frame.pins;
  const corners = Object.entries(c.corners);
  return (
    <div className="configuration sign">
      <div className="cbar">
        <ShieldCheck />
        <b style={{ color: c.passed ? "var(--accent)" : "orange" }}>
          {c.passed ? "Open PDK checks passed" : "Review required"}
        </b>
        <span>SKY130A · {c.revision.slice(0, 10)}</span>
        <span className="grow" />
        <a download href={base + "signoff.json"}>
          <Download />
          Report JSON
        </a>
      </div>
      <div className="audit">
        <section>
          <h3>{a ? "Core transistor LVS" : "Transistor LVS"}</h3>
          <b>{l.passed ? "Match" : "Mismatch"}</b>
          <p>
            {l.nets.join(" / ")} nets · {l.instances.join(" / ")} instances
          </p>
          <p>
            {l.ports} ports · {l.cells} cell comparisons
          </p>
          {!!l.floating.length && (
            <p>Floating ports · {l.floating.join(", ")}</p>
          )}
          <a download href={base + "lvs.out"}>
            Netgen comparison
          </a>
        </section>
        <section>
          <h3>Design rules</h3>
          <b>{c.magic + c.routing.drc} markers</b>
          <p>
            Magic {a ? "core" : "full"} DRC · {c.magic} <br />
            KLayout BEOL / grid · {c.routing.drc}
          </p>
          <p>Core antenna nets · {c.routing.antenna}</p>
          <a download href={base + "magic.log"}>
            Magic log
          </a>
        </section>
        <section>
          <h3>{a ? "GPIOv2 · ESD clamps" : "Bond pads"}</h3>
          <b>{pads.length} terminals</b>
          <p>
            {pads.filter((p) => p.direction === "INPUT").length} inputs ·{" "}
            {pads.filter((p) => p.direction === "OUTPUT").length} outputs ·{" "}
            {pads.filter((p) => p.direction === "INOUT").length} supplies
          </p>
          <p>
            {c.links.length
              ? c.links.slice(0, 5).join(", ")
              : a
                ? a.probes + " metal probes passed"
                : "All pad routes connected"}
          </p>
          <a download href={base + "pinout.csv"}>
            Pinout CSV
          </a>
        </section>
      </div>
      {c.ioOrigin && <Origin origin={c.ioOrigin} base={base} />}
      {c.routing.drc > 0 && (
        <Markers key={base} count={c.routing.drc} base={base} />
      )}
      {a && (
        <>
          <details open>
            <summary className="warning">
              Engineering sample · release review required
            </summary>
            <p>{a.remaining.join(" · ")}</p>
          </details>
          <Analysis active={a} base={base} />
        </>
      )}
      <h3>Post-route timing · ns</h3>
      <table>
        <thead>
          <tr>
            {[
              "Corner",
              "Setup",
              "Hold",
              "TNS max / min",
              "Violations",
              "Status",
              "",
            ].map((x) => (
              <th key={x}>{x}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {corners.map(([name, r]) => (
            <tr key={name} title={r.library}>
              <td>
                {cornerNames[name.split("_")[0]]}
                {r.rc && " / " + r.rc}
              </td>
              <td>{r.setup.toFixed(4)}</td>
              <td>{r.hold.toFixed(4)}</td>
              <td>
                {r.setupTns} / {r.holdTns}
              </td>
              <td>{r.violations}</td>
              <td style={{ color: r.passed ? "var(--accent)" : "orange" }}>
                {r.passed ? "Pass" : "Review"}
              </td>
              <td>
                <a download href={base + name + ".rpt"}>
                  <Download />
                  STA
                </a>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {a ? (
        <p>
          OpenRCX on the core with estimated feed RC and {a.gpioPF} pF load at
          each GPIO OUT pin. Setup and hold cover the logic interface. External
          loads and pad delays still require I/O timing review.
        </p>
      ) : (
        <p>
          OpenRCX core extraction · nominal RC on pad routes · {c.padPF} pF per
          pad. The same interconnect model is used across all three cell
          corners.
        </p>
      )}
      <details>
        <summary>Timing coverage</summary>
        {corners.map(([name, r]) => (
          <p key={name}>
            {cornerNames[name.split("_")[0]]}
            {r.rc && " / " + r.rc} · {r.unloaded} unloaded drivers ·{" "}
            {r.missing.length} missing · {r.partial} partial.{" "}
            {[...r.missing, ...r.warnings].join(" ")}
          </p>
        ))}
      </details>
      {!a && (
        <p>
          These bare pads have no ESD clamps, voltage conversion or package
          model. This report covers experimental open PDK checks. Foundry
          qualification is still required.
        </p>
      )}
      <details>
        <summary>Pad map · {c.frame.master}</summary>
        <table>
          <thead>
            <tr>
              {[
                "Name",
                "Direction",
                "Side",
                "X / Y (µm)",
                "Feed",
                "Length (µm)",
                "Wire (pF)",
              ].map((x) => (
                <th key={x}>{x}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {pads.map((p) => (
              <tr key={p.pin ?? p.name}>
                <td>
                  {p.pin && p.pin + " · "}
                  {p.name}
                </td>
                <td>{p.direction}</td>
                <td>{p.side}</td>
                <td>
                  {p.x} / {p.y}
                </td>
                <td>M{p.metal}</td>
                <td>{p.length}</td>
                <td>{p.direction === "INOUT" ? "—" : p.pF.toFixed(4)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
      <details>
        <summary>Verification files</summary>
        <div className="fields">
          {[...checkFiles, ...(a ? activeFiles : [])].map((f) => (
            <a download key={f} href={base + f}>
              <Download />
              {f}
            </a>
          ))}
        </div>
        <p>GDSII SHA-256 · {c.sha256}</p>
      </details>
    </div>
  );
}

function Origin({ origin, base }: { origin: IOOrigin; base: string }) {
  return (
    <details className="io-origin">
      <summary className={origin.explained ? "" : "warning"}>
        I/O comparison ·{" "}
        {origin.explained
          ? origin.matched + " markers match isolated PDK cells"
          : "unexplained differences"}
      </summary>
      <p>
        {origin.matched} matched, including {origin.transformed} after placement
        transforms. {origin.fullOnly} appear only on the die and{" "}
        {origin.libraryOnly} only in the reference. {origin.masters} I/O cell
        types checked.
      </p>
      {origin.changedMasters.length > 0 && (
        <p className="warning">
          Changed cell hierarchies · {origin.changedMasters.join(", ")}
        </p>
      )}
      <p>
        Studio repeats the spacing checks on separated cells read directly from
        the PDK. These counts describe the reference. All full-die findings
        still require review.
      </p>
      <table>
        <thead>
          <tr>
            <th>Metal</th>
            <th>Narrow</th>
            <th>Wide to narrow</th>
            <th>Wide</th>
          </tr>
        </thead>
        <tbody>
          {Object.entries(origin.branches).map(([metal, row]) => (
            <tr key={metal}>
              <td>{metal.toUpperCase()}</td>
              <td>{row.narrow}</td>
              <td>{row.wideToNarrow}</td>
              <td>{row.wide}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="chipLinks">
        <a download href={base + "io-origin.json"}>
          <Download />
          Comparison JSON
        </a>
        <a download href={base + "io-library.lyrdb"}>
          <Download />
          Isolated cell report
        </a>
      </div>
    </details>
  );
}

type CellMarkers = { count: number; shapes: string[] };

function Markers({ base, count }: { base: string; count: number }) {
  const [groups, setGroups] = useState<
    Array<[string, Map<string, CellMarkers>]>
  >([]);
  const [message, show] = useState("Loading report…");
  async function load() {
    if (groups.length) return;
    try {
      const r = await fetch(base + "checks.lyrdb");
      if (!r.ok) throw Error("Missing marker database");
      const blob = await r.blob();
      if (blob.size > 12 * 1024 * 1024)
        throw Error("Download the large report to inspect it in KLayout");
      const xml = new DOMParser().parseFromString(
        await blob.text(),
        "application/xml",
      );
      const items = xml.querySelectorAll("item");
      if (xml.querySelector("parsererror"))
        throw Error("Invalid KLayout report");
      let total = 0;
      const result = new Map<string, Map<string, CellMarkers>>();
      for (const node of Array.from(items)) {
        const rule =
          node.querySelector("category")?.textContent?.replaceAll("'", "") ??
          "Unknown";
        const cell = node.querySelector("cell")?.textContent ?? "Top";
        const cells = result.get(rule) ?? new Map<string, CellMarkers>();
        const marks = cells.get(cell) ?? { count: 0, shapes: [] as string[] };
        const n = Number(node.querySelector("multiplicity")?.textContent ?? 1);
        if (!Number.isSafeInteger(n) || n < 1)
          throw Error("Invalid marker multiplicity");
        total += n;
        marks.count += n;
        const geometry = node.querySelector("value")?.textContent ?? "";
        marks.shapes.push(n === 1 ? geometry : n + " × " + geometry);
        cells.set(cell, marks);
        result.set(rule, cells);
      }
      if (total !== count)
        throw Error("Marker count differs from signoff report");
      setGroups(Array.from(result));
    } catch (error) {
      show(String(error));
    }
  }
  return (
    <details
      onToggle={(e) => {
        if (e.currentTarget.open) void load();
      }}
    >
      <summary>Inspect {count} KLayout markers</summary>
      <p>
        Coordinates are local to the cell in the hierarchical report. No waivers
        are applied.
      </p>
      <a download href={base + "checks.lyrdb"}>
        Download KLayout database
      </a>
      {!groups.length && <p>{message}</p>}
      {groups.map(([rule, cells]) => (
        <details key={rule} className="drcGroup">
          <summary>
            {rule} ·{" "}
            {Array.from(cells.values()).reduce((n, s) => n + s.count, 0)}{" "}
            markers · {cells.size} cells
          </summary>
          {Array.from(cells).map(([cell, marks]) => (
            <details key={cell}>
              <summary>
                {cell} · {marks.count}
              </summary>
              {marks.shapes.map((m, i) => (
                <p key={i}>
                  <code>{m}</code>
                </p>
              ))}
            </details>
          ))}
        </details>
      ))}
    </details>
  );
}
