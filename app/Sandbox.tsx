import { useState } from "react";
import { ShieldCheck } from "lucide-react";
import { bench, inferPorts, vectors } from "./bench";
import { revision, type Layout } from "./physicalModel";
import type { Project } from "./studio";
export function Sandbox({
  project,
  change,
  run,
  busy,
  available,
  layout,
  status,
}: {
  project: Project;
  change: (v: Partial<Project>) => void;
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
