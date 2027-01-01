import { Activity, Terminal, CheckCheck, Layers } from "lucide-react";
import { signature, type Project, type Metrics } from "./studio";
import type { diagnostics } from "./analysis";
import Waves from "./Waves";

type Issue = ReturnType<typeof diagnostics>[number];
export default function Results({
  p,
  panel,
  setPanel,
  log,
  wave,
  net,
  waveSource,
  metrics,
  snapshots,
  problems,
  outdated,
  jump,
  technology,
}: {
  p: Project;
  panel: string;
  setPanel: (panel: string) => void;
  log: string;
  wave: string;
  net: string;
  waveSource: string;
  metrics?: Metrics;
  snapshots: Record<string, string>;
  problems: Issue[];
  outdated: boolean;
  jump: (issue: Issue) => void;
  technology: string;
}) {
  const files = Object.keys(p.files);
  const output = panel === "Waveforms" ? wave : panel === "Netlist" ? net : "";
  const stale =
    output &&
    snapshots[panel === "Waveforms" ? "Run" : "Synthesize"] !==
      signature(p) +
        (panel === "Waveforms" && waveSource !== "Run" ? p.sandbox || "" : "");
  return (
    <div className="bottom">
      <div className="tabs">
        {[
          ["Waveforms", Activity],
          ["Console", Terminal],
          ["Problems", CheckCheck],
          ["Netlist", Layers],
          ["Timing", Activity],
        ].map(([name, Icon]: any) => (
          <button
            key={name}
            className={panel === name ? "active" : ""}
            onClick={() => setPanel(name)}
          >
            <Icon />
            {name}
            {name === "Problems" ? " (" + problems.length + ")" : ""}
          </button>
        ))}
      </div>
      {output && (
        <div
          style={{
            display: "flex",
            alignItems: "center",
            padding: "4px 12px",
            color: "orange",
          }}
        >
          {panel === "Waveforms" && (
            <span style={{ color: "var(--muted)" }}>
              {waveSource !== "Run"
                ? waveSource === "Sandbox"
                  ? "Sandbox · Icarus"
                  : waveSource
                : "Verilator"}
            </span>
          )}{" "}
          {stale ? "Earlier result · source or settings changed" : ""}
          <button
            style={{ marginLeft: "auto", color: "var(--accent)" }}
            onClick={() => {
              const a = document.createElement("a");
              a.href = URL.createObjectURL(new Blob([output]));
              a.download = panel === "Waveforms" ? "trace.vcd" : "netlist.v";
              a.click();
              setTimeout(() => URL.revokeObjectURL(a.href), 1000);
            }}
          >
            Download {panel === "Waveforms" ? "VCD" : "netlist"}
          </button>
        </div>
      )}
      {panel === "Problems" ? (
        <div>
          {outdated && <p>Earlier diagnostics · verify again after edits</p>}
          {!problems.length && (
            <p>
              No source locations reported. See Console for full tool output.
            </p>
          )}
          {problems.map((i, k) => (
            <button
              className="issue"
              key={k}
              disabled={outdated || !files.includes(i.file)}
              onClick={() => {
                jump(i);
              }}
            >
              <b style={{ color: i.warning ? "orange" : "salmon" }}>
                {i.warning ? "Warning" : "Error"} · {i.file}:{i.line}:{i.column}
              </b>
              {i.message}
            </button>
          ))}
        </div>
      ) : panel === "Timing" ? (
        metrics ? (
          <>
            <div className="cbar">
              <b>
                Nangate45 · {metrics.clock} · {metrics.period} ns
              </b>
              <span className="grow" />
              <button
                onClick={() => {
                  const a = document.createElement("a");
                  a.download = "mapped.v";
                  a.href = URL.createObjectURL(new Blob([metrics.net]));
                  a.click();
                  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
                }}
              >
                Download mapped netlist
              </button>
            </div>
            {(snapshots.Analyze !== signature(p) ||
              metrics.clock !== (p.clock ?? "clk") ||
              metrics.period !== (p.period ?? 10)) && (
              <p style={{ color: "orange" }}>
                Earlier analysis · rerun after changes
              </p>
            )}
            <div className="metrics">
              <span>
                Cell area <b>{metrics.area} µm²</b>
              </span>
              <span>
                Setup slack{" "}
                <b
                  style={{
                    color: metrics.slack < 0 ? "salmon" : "var(--accent)",
                  }}
                >
                  {metrics.slack} ns
                </b>
              </span>
              <span>
                Estimated power <b>{+(metrics.power * 1e6).toFixed(3)} µW</b>
              </span>
            </div>
            <p>
              Pre-layout estimates · ideal clock · register paths only · default
              activity · no extracted parasitics
            </p>
            <pre>{metrics.report}</pre>
          </>
        ) : (
          <p>
            {technology ||
              "Set the clock port and period, then choose Analyze."}
          </p>
        )
      ) : panel === "Waveforms" ? (
        <Waves data={wave} />
      ) : (
        <pre>
          {panel === "Console"
            ? log || "Ready"
            : net || "Synthesize to generate a gate-level netlist."}
        </pre>
      )}
    </div>
  );
}
