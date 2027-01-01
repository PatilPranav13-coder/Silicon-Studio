import { Settings2 } from "lucide-react";
import type { Project, Catalog } from "./studio";

export default function Properties({
  p,
  info,
  file,
  canvas,
  change,
  manage,
}: {
  p: Project;
  info: Catalog;
  file: string;
  canvas: boolean;
  change: (fields: Partial<Project>) => void;
  manage: (remove: boolean) => void;
}) {
  return (
    <aside className="right">
      <h3>
        <Settings2 />
        Properties
      </h3>
      <label>
        Project name
        <input
          value={p.name}
          onChange={(e) => change({ name: e.target.value })}
        />
      </label>
      <label>
        Top module
        <input
          value={p.top}
          onChange={(e) => change({ top: e.target.value })}
        />
      </label>
      <label>
        Testbench module
        <input
          value={p.bench}
          onChange={(e) => change({ bench: e.target.value })}
        />
      </label>
      <h3>Nangate45 · typical</h3>
      {info.technology ? (
        <p>{info.technology}</p>
      ) : (
        <>
          <label>
            Clock port
            <input
              value={p.clock ?? "clk"}
              onChange={(e) => change({ clock: e.target.value })}
            />
          </label>
          <label>
            Period (ns)
            <input
              type="number"
              min="0.01"
              step="any"
              value={p.period ?? 10}
              onChange={(e) => change({ period: Number(e.target.value) })}
            />
          </label>
        </>
      )}
      {!canvas && (
        <>
          <h3>Active file</h3>
          <p>{file}</p>
          <div style={{ display: "flex" }}>
            <button onClick={() => manage(false)}>Rename</button>
            <button onClick={() => manage(true)}>Remove</button>
          </div>
          <p>
            {file.endsWith(".sv") ? "SystemVerilog" : "Verilog"} ·{" "}
            {p.files[file].split("\n").length} lines
          </p>
        </>
      )}
      <h3>Toolchain</h3>
      {Object.entries(info.tools).map(([name, v]) => (
        <p key={name} title={v}>
          <strong>●</strong>{" "}
          {v ? v.split(" ").slice(0, 2).join(" ") : name + " unavailable"}
        </p>
      ))}
    </aside>
  );
}
