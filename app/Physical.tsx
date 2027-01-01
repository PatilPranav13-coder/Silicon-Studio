import { useAccount } from "./Account";
import { useState, useEffect } from "react";
import { Download, Layers, RotateCw } from "lucide-react";
import PackageView from "./Package";
import Signoff from "./Signoff";
import LayoutViewer from "./LayoutViewer";
import {
  defaults,
  revision,
  type Settings,
  type Layout,
} from "./physicalModel";
import type { Project } from "./studio";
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
  project: Project;
  change: (v: Partial<Project>) => void;
  info: any;
  refresh: () => Promise<void>;
  run: (action: string) => void;
  busy: boolean;
  status: string;
  layout?: Layout;
  id: string;
}) {
  const { api } = useAccount();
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
      const data = await api(
        "/technology/" + key + "/" + op,
        undefined,
        "POST",
      );
      await refresh();
      M(
        data.valid ? "Files verified · " + key : "Check missing files · " + key,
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
              (info.managedKits
                ? "The operator manages process kits offline."
                : info.admin
                  ? "Changes apply to all accounts on this server."
                  : "Only administrators can install or change process kits.")}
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
                  disabled={!info.admin || busy || managing || !k.valid}
                  onClick={() => manage(k.key, k.active ? "disable" : "enable")}
                >
                  {k.active ? "Disable" : "Enable"}
                </button>
                {info.admin && !k.valid && k.builtin && (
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
              <LayoutViewer key={layout.job} data={layout} base={url} />
            )}
          </>
        )
      )}
    </div>
  );
}
