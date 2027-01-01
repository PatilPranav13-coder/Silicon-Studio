import { useState } from "react";
import { Download } from "lucide-react";
import type { Checks } from "./Signoff";
export type Active = {
  rc: Record<
    string,
    {
      nets: number;
      capPF: number;
      resOhm: number;
      feedPF: number;
      rules: string;
    }
  >;
  grid: Record<
    string,
    {
      rc: string;
      volts: number;
      mW: number;
      lossMV: number;
      percent: number;
      passed: boolean;
      VDD: Rail;
      VSS: Rail;
      warnings: string[];
    }
  >;
  activity: number;
  dropLimit: number;
  gpioPF: number;
  probes: number;
  remaining: string[];
  package: {
    bonds: number;
    nc: number;
    name: string;
    bodyMM: number;
    pitchMM: number;
    dieMM: number;
    minGapUM: number;
    longestMM: number;
    issues: string[];
    passed: boolean;
    exposedPad: string;
  };
};
type Rail = { gridMV: number; peakMA: number; feedMV: number; feedOhm: number };
export const activeFiles = [
  "packaged.v",
  "gpio_models.v",
  "probes.json",
  "bonds.csv",
  "bondmap.svg",
  "QFN48.kicad_mod",
  "bonds.spice",
  "voltages.csv",
  "currents.csv",
  "integrity.tcl",
  "extract_rc.tcl",
  ...["min", "nom", "max"].flatMap((r) => [
    "core_" + r + ".spef",
    "io_" + r + ".spef",
    "extract_" + r + ".log",
  ]),
  ...["slow", "typical", "fast"].map((c) => "power_" + c + ".rpt"),
  "slow_min.rpt",
  "slow_nom.rpt",
  "typical_min.rpt",
  "typical_max.rpt",
  "fast_nom.rpt",
  "fast_max.rpt",
];
export function Analysis({
  active: a,
  base,
}: {
  active: Active;
  base: string;
}) {
  return (
    <>
      <h3>Power integrity · core supply</h3>
      <table>
        <thead>
          <tr>
            {[
              "PVT / RC",
              "Power (mW)",
              "VDD drop (mV)",
              "VSS rise (mV)",
              "Feeds (mV)",
              "Total loss",
              "Report",
            ].map((x) => (
              <th key={x}>{x}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {Object.entries(a.grid).map(([name, g]) => (
            <tr key={name}>
              <td>
                {name} / {g.rc}
              </td>
              <td>{g.mW.toFixed(4)}</td>
              <td>{g.VDD.gridMV.toFixed(3)}</td>
              <td>{g.VSS.gridMV.toFixed(3)}</td>
              <td>{(g.VDD.feedMV + g.VSS.feedMV).toFixed(3)}</td>
              <td style={{ color: g.passed ? "var(--accent)" : "orange" }}>
                {g.percent.toFixed(3)}%{!g.passed && " · Review"}
              </td>
              <td>
                <a download href={base + "power_" + name + ".rpt"}>
                  PDNSim
                </a>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p>
        Static grid analysis with {a.activity} input transitions per cycle and a{" "}
        {a.dropLimit}% loss budget. Total includes estimated M4/M5 feeds and
        bond wire resistance. GPIO power, switching noise and EM limits remain
        unverified.
      </p>
      <div className="chipLinks">
        <a download href={base + "voltages.csv"}>
          Terminal voltages
        </a>
        <a download href={base + "currents.csv"}>
          Segment currents
        </a>
      </div>
      <h3>Interconnect extraction</h3>
      <table>
        <thead>
          <tr>
            {[
              "RC",
              "Core nets",
              "Σ net C (pF)",
              "Σ segment R (Ω)",
              "Feed C (pF)",
              "SPEF",
            ].map((x) => (
              <th key={x}>{x}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {Object.entries(a.rc).map(([name, r]) => (
            <tr key={name} title={r.rules}>
              <td>{name}</td>
              <td>{r.nets}</td>
              <td>{r.capPF.toFixed(4)}</td>
              <td>{r.resOhm.toFixed(1)}</td>
              <td>{r.feedPF.toFixed(4)}</td>
              <td>
                <div className="chipLinks">
                  <a download href={base + "core_" + name + ".spef"}>
                    Core
                  </a>
                  <a download href={base + "io_" + name + ".spef"}>
                    With feeds
                  </a>
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}
export default function PackageView({
  checks,
  base,
}: {
  checks: Checks;
  base: string;
}) {
  const [filter, setFilter] = useState("");
  const [selected, select] = useState(1);
  const a = checks.active!;
  const p = a.package;
  const pins = Array.from(
    { length: 48 },
    (_, i) =>
      checks.frame.pins.find((x) => x.pin === i + 1) ?? {
        pin: i + 1,
        name: "NC",
        direction: "NC",
        side: "WSEN"[Math.floor(i / 12)],
        x: 0,
        y: 0,
        master: "No bond",
      },
  );
  const pin = pins[selected - 1];
  const colors: Record<string, string> = {
    INPUT: "#67b8f4",
    OUTPUT: "#73d8b5",
    INOUT: "#efb357",
    NC: "#617183",
  };
  return (
    <div className="configuration packageView">
      <div className="cbar">
        <b>
          {p.name} · {p.bodyMM} × {p.bodyMM} mm
        </b>
        <span>{p.pitchMM} mm pitch</span>
        <span className="grow" />
        <a href={base + "bondmap.svg"} download>
          <Download />
          Bond map
        </a>
      </div>
      <div className="packageGrid">
        <div>
          <svg
            viewBox="-3800 -3800 7600 7600"
            aria-label="QFN48 top view"
            className="wireMap"
          >
            <rect
              x="-3500"
              y="-3500"
              width="7000"
              height="7000"
              rx="150"
              fill="#1a2536"
              stroke="#526176"
              strokeWidth={15}
            />
            <circle cx="-3240" cy="-3230" r="80" fill="#efb357" />
            <rect
              x="-2000"
              y="-2000"
              width="4000"
              height="4000"
              rx="100"
              fill="#253548"
            />
            <rect
              x="-950"
              y="-950"
              width="1900"
              height="1900"
              stroke="#8ca6bb"
              strokeWidth={12}
              fill="#101824"
            />
            <g textAnchor="middle" fill="#d4dfed">
              <text y="-180" fontSize="152">
                PIN {selected}
              </text>
              <text
                y="90"
                fontSize={Math.min(200, 1450 / pin.name.length)}
                fill={colors[pin.direction]}
              >
                {pin.name}
              </text>
              <text y="320" fontSize="122">
                {pin.direction === "INOUT" ? "SUPPLY" : pin.direction}
              </text>
            </g>
            {pins.map((r, i) => {
              const angle = Math.floor(i / 12),
                v = ((i % 12) - 5.5) * 500;
              const xy = [
                [-2250, v],
                [v, 2250],
                [2250, -v],
                [-v, -2250],
              ][angle];
              const on = selected === r.pin;
              const color = on ? "#fff" : colors[r.direction];
              return (
                <g
                  key={r.pin}
                  onClick={() => select(i + 1)}
                  style={{ cursor: "pointer" }}
                  opacity={
                    !filter ||
                    r.name.toLowerCase().includes(filter.toLowerCase()) ||
                    String(r.pin) === filter
                      ? 1
                      : 0.16
                  }
                >
                  <title>
                    {r.pin} · {r.name}
                  </title>
                  <g transform={`rotate(${-90 * angle})`}>
                    <path
                      d={`M-3200 ${v} L-2250 ${v * 0.6}`}
                      stroke={on ? color : "#43566d"}
                      strokeWidth={on ? 112 : 80}
                    />
                    <rect
                      x={-3510}
                      y={v - 132}
                      width="448"
                      height="264"
                      rx="35"
                      fill={color}
                    />
                    <text
                      transform={`rotate(${angle * 90} -3280 ${v})`}
                      x="-3280"
                      y={v + 55}
                      fill="#101824"
                      fontSize="163"
                      textAnchor="middle"
                    >
                      {i + 1}
                    </text>
                  </g>
                  {r.direction !== "NC" && (
                    <path
                      d={`M ${angle % 2 ? xy[0] * 0.6 : xy[0]} ${angle % 2 ? xy[1] : xy[1] * 0.6} L ${r.x - 950} ${950 - r.y}`}
                      stroke={color}
                      strokeWidth={on ? 45 : 21}
                      strokeLinecap="round"
                    />
                  )}
                </g>
              );
            })}
          </svg>
          <div className="packageLegend">
            {Object.keys(colors).map((k) => (
              <span key={k} style={{ color: colors[k] }}>
                {k === "INOUT" ? "Supply" : k.toLowerCase()}
              </span>
            ))}
          </div>
          <p>
            Top view · Pin 1 at upper left · {p.dieMM} mm die
            <br />
            {pin.master}{" "}
            {pin.direction !== "NC" && (
              <>
                <br />
                Pad center {pin.x} × {pin.y} µm from die origin
              </>
            )}
          </p>
        </div>
        <div>
          <p>
            {p.bonds} wires · {p.nc} unused · {p.longestMM.toFixed(3)} mm
            longest loop
            <br />
            {p.minGapUM} µm minimum projected center spacing
          </p>
          {!p.passed && <b className="warning">{p.issues.join(" · ")}</b>}
          <input
            value={filter}
            placeholder="Find pin or signal"
            aria-label="Find pin or signal"
            onChange={(e) => setFilter(e.target.value)}
          />
          <div className="pinList">
            {pins.map(
              (r, i) =>
                (r.name.toLowerCase().includes(filter.toLowerCase()) ||
                  String(r.pin) === filter) && (
                  <button
                    key={i}
                    className={i + 1 === selected ? "selected" : ""}
                    onClick={() => select(i + 1)}
                  >
                    <span>{r.pin}</span>
                    <span style={{ color: colors[r.direction] }}>{r.name}</span>
                    <span>{r.side}</span>
                  </button>
                ),
            )}
          </div>
          <div className="chipLinks">
            {["bonds.csv", "bonds.spice", "QFN48.kicad_mod"].map((f) => (
              <a key={f} download href={base + f}>
                {f}
              </a>
            ))}
          </div>
          <p>
            Engineering footprint · 25 µm gold wires with 20% loop allowance.
            Exposed pad {p.exposedPad}. Confirm finger geometry and clearances
            with the assembly house.
          </p>
        </div>
      </div>
    </div>
  );
}
