"use client";
import { useState, useEffect, useRef } from "react";
import {
  Cpu,
  FolderOpen,
  Save,
  Plus,
  Play,
  CheckCheck,
  Layers,
  Sun,
  Search,
  ChevronDown,
  FileCode2,
  Boxes,
  Activity,
  Terminal,
  History,
  Settings2,
  Network,
  CircuitBoard,
} from "lucide-react";
import { bench } from "./bench";
import Logic, { Gate } from "./Logic";
import Circuit from "./Circuit";
import { diagnostics, Result } from "./analysis";
import { Physical, Sandbox, Settings, Layout, revision } from "./Physical";
import Waves from "./Waves";
type Project = {
  physical?: Settings;
  sandbox?: string;
  schematic?: Gate[];
  clock?: string;
  period?: number;
  name: string;
  files: Record<string, string>;
  tests: string[];
  top: string;
  bench: string;
};
type Job = {
  signoff?: boolean;
  tapeout?: boolean;
  pdk?: string;
  layout?: string;
  stage?: string;
  review?: boolean;
  started?: number;
  action: string;
  id: string;
  status: string;
};
async function api(path = "", body?: Project, method = "PUT") {
  const r = await fetch(
    "/api" + path,
    body
      ? {
          method,
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        }
      : {},
  );
  if (!r.ok) throw Error(await r.text());
  return r.json();
}
function Editor({
  issues,
  jump,
  value,
  update,
  light,
}: {
  issues: ReturnType<typeof diagnostics>;
  jump?: { line: number; column: number };
  value: string;
  update: (s: string) => void;
  light: boolean;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [instance, ready] = useState<any>();
  useEffect(() => {
    if (!instance || !instance.getModel()) return;
    const m = (window as any).monaco;
    m.editor.setModelMarkers(
      instance.getModel(),
      "eda",
      issues.map((i) => ({
        startLineNumber: i.line,
        endLineNumber: i.line,
        startColumn: i.column,
        endColumn: i.column + 1,
        message: i.message,
        severity: i.warning ? m.MarkerSeverity.Warning : m.MarkerSeverity.Error,
      })),
    );
  }, [instance, issues]);
  useEffect(() => {
    if (instance && jump && instance.getModel()) {
      instance.setPosition({ lineNumber: jump.line, column: jump.column });
      instance.revealLineInCenter(jump.line);
      instance.focus();
    }
  }, [instance, jump]);
  useEffect(() => {
    let gone = false,
      editor: any;
    const w = window as any;
    function start() {
      w.require.config({ paths: { vs: "/vs" } });
      w.require(["vs/editor/editor.main"], () => {
        if (gone) return;
        const m = w.monaco;
        if (!w.hdl) {
          w.hdl = true;
          m.languages.register({ id: "hdl" });
          m.languages.setMonarchTokensProvider("hdl", {
            tokenizer: {
              root: [
                [/\/\/.*/, "comment"],
                [
                  /\b(module|endmodule|always|always_ff|initial|begin|end|if|else|posedge|negedge|assign|input|output|reg|wire|logic|parameter|for|case|endcase)\b/,
                  "keyword",
                ],
                [/\d+('[bhdo]\w+)?/, "number"],
                [/".*?"/, "string"],
              ],
            },
          });
          m.editor.defineTheme("studio", {
            base: "vs-dark",
            inherit: true,
            rules: [
              { token: "keyword", foreground: "bf99ff" },
              { token: "number", foreground: "ffbc83" },
              { token: "comment", foreground: "789a96" },
            ],
            colors: {
              "editor.background": "#10151e",
              "editor.lineHighlightBackground": "#18202d",
              "editorLineNumber.foreground": "#56657a",
            },
          });
        }
        editor = m.editor.create(ref.current, {
          value,
          language: "hdl",
          theme: light ? "vs" : "studio",
          automaticLayout: true,
          minimap: { enabled: false },
          fontSize: 14,
          lineHeight: 22,
          padding: { top: 14 },
          scrollBeyondLastLine: false,
        });
        ready(editor);
        editor.onDidChangeModelContent(() => update(editor.getValue()));
      });
    }
    if (w.require?.config) start();
    else if (w.loading) w.loading.then(() => !gone && start());
    else {
      const script = document.createElement("script");
      script.src = "/vs/loader.js";
      w.loading = new Promise((resolve) => (script.onload = resolve));
      w.loading.then(() => !gone && start());
      document.head.append(script);
    }
    return () => {
      gone = true;
      const model = editor?.getModel();
      editor?.dispose();
      model?.dispose();
    };
  }, []);
  return <div ref={ref} style={{ flex: 1, minHeight: 0 }} />;
}
export default function Studio() {
  const [p, set] = useState<Project>(),
    [key, K] = useState(""),
    [file, F] = useState(""),
    [light, L] = useState(false),
    [panel, P] = useState("Waveforms"),
    [info, I] = useState<any>(),
    [dialog, D] = useState(""),
    [query, Q] = useState(""),
    [jobs, J] = useState<Job[]>([]),
    [wave, W] = useState(""),
    [net, N] = useState(""),
    [log, G] = useState(""),
    [status, S] = useState("Loading"),
    [busy, B] = useState(false);
  const [diagram, show] = useState(false),
    [result, R] = useState<Result>(),
    [jump, go] = useState<ReturnType<typeof diagnostics>[number]>(),
    [logSource, record] = useState("");
  const [metrics, M] = useState<{
    area: number;
    power: number;
    slack: number;
    period: number;
    clock: string;
    net: string;
    report: string;
  }>();
  const [canvas, draw] = useState(false);
  const [mode, screen] = useState(""),
    [layout, setLayout] = useState<Layout>(),
    [progress, stage] = useState(""),
    [waveSource, origin] = useState("");
  const generation = useRef(0);
  const [snapshots, snapshot] = useState<Record<string, string>>({});
  const latest = useRef(p);
  latest.current = p;
  const pending = useRef(Promise.resolve());
  function signature(project: Project) {
    return JSON.stringify([
      project.top,
      project.bench,
      project.tests,
      project.files,
    ]);
  }
  async function open(id: string) {
    const g = ++generation.current;
    const { project, runs } = await api("/" + id);
    if (g !== generation.current) return;
    M(undefined);
    setLayout(undefined);
    origin("");
    R(undefined);
    screen("");
    draw(false);
    show(false);
    go(undefined);
    K(id);
    localStorage.project = id;
    set(project);
    F(Object.keys(project.files)[0]);
    J(runs);
    S("Saved");
    W("");
    N("");
    G("");
    P("Waveforms");
    for (const action of ["Run", "Synthesize", "Analyze", "Physical"]) {
      const j = runs.find(
        (x: Job) =>
          (x.action === action ||
            (action === "Run" && x.action === "Sandbox")) &&
          x.status === "Passed",
      );
      if (j && g === generation.current) await inspect(j, id, false);
    }
    const live = runs.find((j: Job) => j.status === "Running");
    if (live && g === generation.current) {
      B(true);
      try {
        let job = live;
        while (job.status === "Running" && g === generation.current) {
          const path = "/" + id + "/" + job.id + "/";
          job = JSON.parse(await api(path + "run.json"));
          stage(job.stage || "Running");
          G(await api(path + "tail"));
          if (job.status === "Running")
            await new Promise((r) => setTimeout(r, 1500));
        }
        if (g === generation.current) {
          J(runs.map((r: Job) => (r.id === job.id ? job : r)));
          await inspect(job, id, true);
        }
      } finally {
        if (g === generation.current) B(false);
      }
    }
  }
  async function inspect(j: Job, id = key, focus = true) {
    const g = generation.current;
    const path = "/" + id + "/" + j.id + "/";
    const text = await api(path + "log");
    if (g !== generation.current) return;
    const source = JSON.parse(await api(path + "source.json"));
    if (g !== generation.current) return;
    record(signature(source));
    G(text);
    if (j.status === "Passed" && j.action !== "Verify") {
      if (j.action === "Physical") {
        const data = JSON.parse(await api(path + "layout.json"));
        if (g !== generation.current) return;
        const congestion = Array.from(
          text
            .split("Final congestion report:")
            .pop()!
            .matchAll(
              /^([a-z]+\d+)\s+\d+\s+\d+\s+([\d.]+)%\s+\d+ \/\s*\d+ \/\s*(\d+)/gim,
            ),
          (m) => ({ layer: m[1], usage: m[2], overflow: m[3] }),
        );
        setLayout({
          ...data,
          congestion,
          clocked: source.physical?.clocked,
          job: j.id,
          signature: revision(source),
        });
        if (focus) {
          screen("Physical");
          draw(false);
          show(false);
          P("Console");
        }
        return;
      }
      if (j.action === "Analyze") {
        const [m, net] = await Promise.all([
          api(path + "metrics.json"),
          api(path + "mapped.v"),
        ]);
        if (g !== generation.current) return;
        M({
          ...JSON.parse(m),
          net,
          report: text.slice(text.lastIndexOf("Startpoint:")),
        });
        snapshot((old) => ({ ...old, Analyze: signature(source) }));
        if (focus) P("Timing");
        return;
      }
      const run = j.action === "Run" || j.action === "Sandbox";
      const result = await api(path + (run ? "trace.vcd" : "netlist.v"));
      if (g !== generation.current) return;
      const extra = run
        ? []
        : await Promise.all([api(path + "cells.json"), api(path + "rtl.json")]);
      if (g !== generation.current) return;
      snapshot((old) => ({
        ...old,
        [run ? "Run" : j.action]:
          signature(source) +
          (j.action === "Sandbox" ? source.sandbox || "" : ""),
      }));
      if (!run && extra[0])
        R({
          top: source.top,
          id: j.id,
          gates: JSON.parse(extra[0]),
          rtl: extra[1] ? JSON.parse(extra[1]) : undefined,
        });
      if (run) {
        W(result);
        origin(
          j.layout
            ? "Gates · " + j.pdk + " · " + j.layout.slice(0, 6)
            : j.action,
        );
      } else N(result);
      if (focus) P(run ? (result ? "Waveforms" : "Console") : "Netlist");
    } else if (focus) {
      if (j.action === "Sandbox" || j.action === "Run") {
        W("");
        origin("");
      }
      P(diagnostics(text).length ? "Problems" : "Console");
    }
  }
  function fail(e: any) {
    G(String(e));
    P("Console");
    S("Error");
  }
  useEffect(() => {
    api()
      .then(async (data) => {
        I(data);
        const id = localStorage.project;
        await open(
          data.projects[id]
            ? id
            : Object.keys(data.projects)[0] || (await api("/new", data.demo)),
        );
      })
      .catch(fail);
  }, []);
  async function save() {
    if (p) {
      const saving = pending.current.then(() => api("/" + key, p));
      pending.current = saving.catch(() => {});
      await saving;
      if (latest.current === p) S("Saved");
    }
  }
  useEffect(() => {
    if (status === "Unsaved") {
      const t = setTimeout(() => save().catch(fail), 900);
      return () => clearTimeout(t);
    }
  }, [p, status]);
  async function run(action: string, gateId?: string) {
    record("");
    stage("Queued");
    B(true);
    P("Console");
    G(action + " in progress…");
    try {
      if (action === "Run" && !p?.tests.length) {
        G("Add a testbench under Testbenches before running simulation.");
        return;
      }
      await pending.current;
      let job = await api(
        "/" + key + "/" + action + (gateId ? "?layout=" + gateId : ""),
        p,
        "POST",
      );
      while (job.status === "Running") {
        await new Promise((r) => setTimeout(r, 800));
        const path = "/" + key + "/" + job.id + "/";
        job = JSON.parse(await api(path + "run.json"));
        stage(job.stage || "Running…");
        G(await api(path + "tail"));
      }
      J([job, ...jobs]);
      await inspect(job);
    } catch (e) {
      fail(e);
    } finally {
      B(false);
    }
  }
  function change(fields: Partial<Project>) {
    set((old) => ({ ...old!, ...fields }));
    S("Unsaved");
  }
  function add(test: boolean) {
    const f = prompt("HDL filename", test ? "test.sv" : "design.v");
    if (!f || !p) return;
    if (!/^[a-zA-Z_]\w{0,63}\.s?v$/.test(f) || f in p.files)
      return alert("Choose a unique .v or .sv filename");
    const name = f.split(".")[0];
    if (test && (!/^[A-Za-z_]\w*$/.test(p.top) || name === p.top))
      return alert("Choose a valid top module and a distinct testbench name");
    change({
      files: {
        ...p.files,
        [f]: test
          ? bench(name, p.top, p.files)
          : "module " + name + " ();\n\nendmodule\n",
      },
      ...(test ? { tests: [...p.tests, f], bench: name } : {}),
    });
    screen("");
    draw(false);
    show(false);
    F(f);
  }
  const commands: Record<string, () => any> = {
    "New project": () => D("New project"),
    "Open project": async () => {
      I(await api());
      D("Open project");
    },
    Save: save,
    Verify: () => run("Verify"),
    Run: () => run(mode === "Sandbox" ? "Sandbox" : "Run"),
    Analyze: () => run("Analyze"),
    Synthesize: () => run("Synthesize"),
    Physical: () => {
      show(false);
      draw(false);
      screen("Physical");
    },
    Sandbox: () => {
      show(false);
      draw(false);
      screen("Sandbox");
    },
    "Toggle theme": () => L(!light),
    "Add source": () => add(false),
    "Add testbench": () => add(true),
  };
  useEffect(() => {
    function shortcut(e: KeyboardEvent) {
      if (e.ctrlKey || e.metaKey) {
        if (["s", "k", "Enter"].includes(e.key)) {
          e.preventDefault();
          if (e.key === "k") {
            Q("");
            D("Commands");
          } else if (!busy)
            (e.key === "s"
              ? save()
              : run(mode === "Sandbox" ? "Sandbox" : "Run")
            ).catch(fail);
        }
      }
      if (e.key === "Escape") D("");
    }
    window.addEventListener("keydown", shortcut, true);
    return () => window.removeEventListener("keydown", shortcut, true);
  });
  if (!p) return <p>{log || "Opening Silicon Studio…"}</p>;
  const problems = diagnostics(log);
  const outdated = !!logSource && logSource !== signature(p);
  const files = Object.keys(p.files);
  const output = panel === "Waveforms" ? wave : panel === "Netlist" ? net : "";
  const stale =
    output &&
    snapshots[panel === "Waveforms" ? "Run" : "Synthesize"] !==
      signature(p) +
        (panel === "Waveforms" && waveSource !== "Run" ? p.sandbox || "" : "");
  function manage(remove: boolean) {
    if (!p) return;
    if (remove && files.length === 1) return alert("Keep at least one file.");
    if (remove && !confirm("Remove " + file + " from this project?")) return;
    const next = remove
      ? ""
      : prompt("Rename file (module names are unchanged)", file);
    if (next === null || next === file) return;
    if (!remove && (!/^[a-zA-Z_]\w{0,63}\.s?v$/.test(next) || next in p.files))
      return alert("Choose a unique .v or .sv filename");
    const updated = Object.fromEntries(
      Object.entries(p.files)
        .map(([k, v]) => [k === file ? next : k, v])
        .filter(([k]) => k),
    );
    change({
      files: updated,
      tests: p.tests.map((k) => (k === file ? next : k)).filter(Boolean),
    });
    F(next || Object.keys(updated)[0]);
  }
  return (
    <main className={light ? "light" : ""}>
      <header>
        <Cpu className="brand" />
        <b>Silicon Studio</b>
        <em />{" "}
        <button disabled={busy} onClick={commands["Open project"]}>
          <FolderOpen />
          {p.name}
          <ChevronDown />
        </button>
        <span className="grow" />
        <button
          onClick={() => {
            D("Commands");
            Q("");
          }}
        >
          <Search />
          Commands <kbd>Ctrl K</kbd>
        </button>
        <button title="Toggle theme" onClick={commands["Toggle theme"]}>
          <Sun />
        </button>
      </header>
      <nav>
        {[
          ["New project", Plus],
          ["Open project", FolderOpen],
          ["Save", Save],
          ["Verify", CheckCheck],
          ["Run", Play],
          ["Synthesize", Layers],
          ["Analyze", Activity],
          ["Physical", Layers],
          ["Sandbox", Cpu],
        ].map(([name, Icon]: any) => (
          <button
            key={name}
            disabled={busy}
            className={
              name === "Run" ? "primary" : mode === name ? "selected" : ""
            }
            onClick={() => Promise.resolve(commands[name]()).catch(fail)}
          >
            <Icon />
            {name.split(" ")[0]}
          </button>
        ))}
        <span className="grow" />
        {busy ? progress : status}
      </nav>
      <article>
        <aside>
          <h3>Explorer</h3>
          <h4>
            <CircuitBoard />
            {p.name}
          </h4>
          {[false, true].map((test) => (
            <div key={String(test)}>
              <h4>
                <ChevronDown />
                {test ? "Testbenches" : "Sources"}
                <button title="Add file" onClick={() => add(test)}>
                  <Plus />
                </button>
              </h4>
              {files
                .filter((f) => p.tests.includes(f) === test)
                .map((f) => (
                  <button
                    key={f}
                    className={file === f ? "selected" : ""}
                    onClick={() => {
                      screen("");
                      draw(false);
                      show(false);
                      go(undefined);
                      F(f);
                    }}
                  >
                    <FileCode2 />
                    {f}
                  </button>
                ))}
            </div>
          ))}
          <h3>
            <Network />
            Source modules
          </h3>
          {files.map((f) =>
            Array.from(p.files[f].matchAll(/\bmodule\s+(\w+)/g), (m) => (
              <button
                key={m.index}
                onClick={() => {
                  screen("");
                  draw(false);
                  show(false);
                  go(undefined);
                  F(f);
                }}
              >
                <Boxes />
                {m[1]}
                {m[1] === p.top ? " · top" : ""}
              </button>
            )),
          )}
          <h3>
            <History />
            Run history
          </h3>
          {jobs.map((j) => (
            <button
              disabled={busy}
              title={
                (j.started
                  ? new Date(j.started * 1000).toLocaleString() + " · "
                  : "") + j.id
              }
              key={j.id}
              onClick={() => inspect(j).catch(fail)}
            >
              {j.layout
                ? "Gates"
                : j.tapeout
                  ? "Active I/O"
                  : j.signoff
                    ? "Signoff"
                    : j.action}
              {j.pdk ? " · " + j.pdk : ""}
              <small
                style={{
                  color:
                    j.status === "Failed"
                      ? "salmon"
                      : j.review
                        ? "orange"
                        : "var(--accent)",
                }}
              >
                {j.review ? "Review" : j.status}
              </small>
            </button>
          ))}
        </aside>
        <section className={mode === "Physical" ? "center fab" : "center"}>
          <div className="tabs">
            <button
              className={canvas ? "active" : ""}
              onClick={() => {
                show(false);
                screen("");
                draw(true);
              }}
            >
              <CircuitBoard />
              Logic
            </button>
            {result && (
              <button
                className={diagram ? "active" : ""}
                onClick={() => {
                  screen("");
                  draw(false);
                  show(true);
                }}
              >
                <Network />
                Circuit
              </button>
            )}
            {files.map((f) => (
              <button
                key={f}
                className={
                  !mode && !diagram && !canvas && f === file ? "active" : ""
                }
                onClick={() => {
                  screen("");
                  draw(false);
                  show(false);
                  go(undefined);
                  F(f);
                }}
              >
                <FileCode2 />
                {f}
              </button>
            ))}
          </div>
          {mode === "Physical" ? (
            <Physical
              id={key}
              project={p}
              change={change}
              info={info}
              refresh={async () => I(await api())}
              run={run}
              busy={busy}
              status={progress}
              layout={layout}
            />
          ) : mode === "Sandbox" ? (
            <Sandbox
              project={p}
              change={change}
              available={info.sandbox}
              layout={layout}
              run={run}
              busy={busy}
              status={progress}
            />
          ) : canvas ? (
            <Logic
              nodes={p.schematic || []}
              update={(nodes) => change({ schematic: nodes })}
              write={(name, text) => {
                const f = name + ".v";
                if (
                  f in p.files ||
                  files.some((k) =>
                    new RegExp("\\bmodule\\s+" + name + "\\b").test(p.files[k]),
                  )
                )
                  throw Error("Choose an unused module name");
                change({ files: { ...p.files, [f]: text } });
                F(f);
                screen("");
                draw(false);
                go(undefined);
              }}
            />
          ) : diagram && result ? (
            <Circuit
              key={result.id}
              result={result}
              stale={snapshots.Synthesize !== signature(p)}
            />
          ) : (
            <Editor
              issues={outdated ? [] : problems.filter((i) => i.file === file)}
              jump={jump?.file === file ? jump : undefined}
              key={key + file + light}
              light={light}
              value={p.files[file]}
              update={(v) => {
                set((old) => ({
                  ...old!,
                  files: { ...old!.files, [file]: v },
                }));
                S("Unsaved");
              }}
            />
          )}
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
                  onClick={() => P(name)}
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
                    a.download =
                      panel === "Waveforms" ? "trace.vcd" : "netlist.v";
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
                {outdated && (
                  <p>Earlier diagnostics · verify again after edits</p>
                )}
                {!problems.length && (
                  <p>
                    No source locations reported. See Console for full tool
                    output.
                  </p>
                )}
                {problems.map((i, k) => (
                  <button
                    className="issue"
                    key={k}
                    disabled={outdated || !files.includes(i.file)}
                    onClick={() => {
                      screen("");
                      draw(false);
                      show(false);
                      F(i.file);
                      go({ ...i });
                    }}
                  >
                    <b style={{ color: i.warning ? "orange" : "salmon" }}>
                      {i.warning ? "Warning" : "Error"} · {i.file}:{i.line}:
                      {i.column}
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
                      Estimated power{" "}
                      <b>{+(metrics.power * 1e6).toFixed(3)} µW</b>
                    </span>
                  </div>
                  <p>
                    Pre-layout estimates · ideal clock · register paths only ·
                    default activity · no extracted parasitics
                  </p>
                  <pre>{metrics.report}</pre>
                </>
              ) : (
                <p>
                  {info.technology ||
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
        </section>
        {!mode && !diagram && (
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
            {Object.entries(info.tools).map(([name, v]: any) => (
              <p key={name} title={v}>
                <strong>●</strong>{" "}
                {v ? v.split(" ").slice(0, 2).join(" ") : name + " unavailable"}
              </p>
            ))}
          </aside>
        )}
      </article>
      <footer>
        ● &nbsp; {busy ? "Processing" : "Local workspace"}{" "}
        <span className="grow" /> {file} &nbsp; · &nbsp; UTF-8 &nbsp; · &nbsp;{" "}
        {jobs.length} runs
      </footer>
      {dialog && (
        <div className="overlay" onClick={() => D("")}>
          <div role="dialog" onClick={(e) => e.stopPropagation()}>
            <h4>
              {dialog}
              <button onClick={() => D("")}>×</button>
            </h4>
            {dialog === "New project" ? (
              <form
                onSubmit={async (e) => {
                  e.preventDefault();
                  const data = new FormData(e.currentTarget);
                  await save();
                  await open(
                    await api("/new", {
                      ...info.demo,
                      name: data.get("name"),
                      ...(data.get("template") === "Blank"
                        ? {
                            files: {
                              "design.v": "module design ();\nendmodule",
                            },
                            top: "design",
                            tests: [],
                          }
                        : {}),
                    }),
                  );
                  D("");
                }}
              >
                <input
                  autoFocus
                  required
                  maxLength={64}
                  name="name"
                  placeholder="Project name"
                />
                <select name="template">
                  <option>4-bit Counter</option>
                  <option>Blank</option>
                </select>
                <button className="primary">Create project</button>
              </form>
            ) : dialog === "Open project" ? (
              Object.keys(info.projects).map((id) => (
                <button
                  key={id}
                  onClick={async () => {
                    await save();
                    await open(id);
                    D("");
                  }}
                >
                  {info.projects[id]}
                </button>
              ))
            ) : (
              <>
                <input
                  autoFocus
                  placeholder="Search commands"
                  value={query}
                  onChange={(e) => Q(e.target.value)}
                />
                {Object.keys(commands)
                  .filter((x) => x.toLowerCase().includes(query.toLowerCase()))
                  .map((x) => (
                    <button
                      key={x}
                      disabled={busy}
                      onClick={() => {
                        D("");
                        Promise.resolve(commands[x]()).catch(fail);
                      }}
                    >
                      {x}
                    </button>
                  ))}
              </>
            )}
          </div>
        </div>
      )}
    </main>
  );
}
