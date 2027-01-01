"use client";
import { useState, useEffect, useRef } from "react";
import {
  Cpu,
  UserRound,
  FolderOpen,
  PanelLeft,
  PanelRight,
  Save,
  Plus,
  Play,
  CheckCheck,
  Layers,
  Sun,
  Search,
  ChevronDown,
  FileCode2,
  Activity,
  Network,
  CircuitBoard,
} from "lucide-react";
import { bench } from "./bench";
import Logic from "./Logic";
import Circuit from "./Circuit";
import { diagnostics, Result } from "./analysis";
import { Physical } from "./Physical";
import { Sandbox } from "./Sandbox";
import { type Layout, revision } from "./physicalModel";
import {
  pendingJob,
  signature,
  type Project,
  type Job,
  type Metrics,
  type Catalog,
} from "./studio";
import Editor from "./Editor";
import Explorer from "./Explorer";
import Properties from "./Properties";
import Results from "./Results";
import ProjectDialog from "./ProjectDialog";
import { AccountGate, AccountMenu, useAccount } from "./Account";
export default function Page() {
  return (
    <AccountGate>
      <Studio />
    </AccountGate>
  );
}

function Studio() {
  const { api, session, signOut } = useAccount();
  const projectKey = "studio-project-" + session.id;
  const [p, set] = useState<Project>(),
    [key, K] = useState(""),
    [file, F] = useState(""),
    [light, L] = useState(false),
    [panel, P] = useState("Waveforms"),
    [info, I] = useState<Catalog>(),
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
  const [metrics, M] = useState<Metrics>();
  const [drawer, setDrawer] = useState<"files" | "properties" | "">("");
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
  async function open(id: string) {
    const g = ++generation.current;
    const { project, runs } = await api("/" + id);
    if (g !== generation.current) return;
    setDrawer("");
    M(undefined);
    setLayout(undefined);
    origin("");
    R(undefined);
    screen("");
    draw(false);
    show(false);
    go(undefined);
    K(id);
    sessionStorage.setItem(projectKey, id);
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
    if (runs.some(pendingJob) && g === generation.current) {
      B(true);
      try {
        // There may be more than one job waiting when this project reopens.
        let current: Job[] = runs;
        while (current.some(pendingJob) && g === generation.current) {
          const live =
            current.find((j) => j.status === "Running") ??
            current.find(pendingJob)!;
          stage(live.stage || live.status);
          G(await api("/" + id + "/" + live.id + "/tail"));
          await new Promise((r) => setTimeout(r, 1000));
          current = (await api("/" + id)).runs;
          if (g !== generation.current) return;
          J(current);
        }
        if (current[0] && g === generation.current)
          await inspect(current[0], id, true);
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
    let cancelled = false;
    api()
      .then(async (data) => {
        if (cancelled) return;
        I(data);
        const id = sessionStorage.getItem(projectKey) || "";
        await open(
          data.projects[id]
            ? id
            : Object.keys(data.projects)[0] || (await api("/new", data.demo)),
        );
      })
      .catch(fail);
    return () => {
      cancelled = true;
      generation.current++;
    };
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
  async function run(action: string, gateId?: string, retry?: Job) {
    record("");
    stage("Queued");
    B(true);
    P("Console");
    G(action + " in progress…");
    try {
      if (!retry && action === "Run" && !p?.tests.length) {
        G("Add a testbench under Testbenches before running simulation.");
        return;
      }
      await pending.current;
      let job = retry
        ? await api(
            "/jobs/" + key + "/" + retry.id + "/retry",
            undefined,
            "POST",
          )
        : await api(
            "/" + key + "/" + action + (gateId ? "?layout=" + gateId : ""),
            p,
            "POST",
          );
      while (pendingJob(job)) {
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
      if (e.key === "Escape") {
        D("");
        setDrawer("");
      }
    }
    window.addEventListener("keydown", shortcut, true);
    return () => window.removeEventListener("keydown", shortcut, true);
  });
  if (!p)
    return (
      <main className="account-page">
        <p>{log || "Opening Silicon Studio…"}</p>
        {log && <button onClick={signOut}>Sign out</button>}
      </main>
    );
  const problems = diagnostics(log);
  const outdated = !!logSource && logSource !== signature(p);
  const files = Object.keys(p.files);
  function selectFile(
    filename: string,
    issue?: ReturnType<typeof diagnostics>[number],
  ) {
    screen("");
    draw(false);
    show(false);
    go(issue);
    F(filename);
  }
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
      {info.trustedLocal && (
        <div className="safety-warning" role="alert">
          <strong>File protection is off (TRUSTED_LOCAL=1).</strong> Native jobs
          are blocked to protect account files. Restart the API with the flag
          unset.
        </div>
      )}
      {info.execution === "unavailable" && (
        <div className="safety-warning" role="alert">
          HDL tools are disabled. Run <code>./setup.sh</code> and restart the
          API to enable protected execution.
        </div>
      )}
      <header>
        <button
          className="panel-toggle"
          title="Explorer"
          aria-label="Explorer"
          aria-expanded={drawer === "files"}
          onClick={() => setDrawer(drawer === "files" ? "" : "files")}
        >
          <PanelLeft />
        </button>
        <Cpu className="brand" />
        <b>Silicon Studio</b>
        <em />{" "}
        <button disabled={busy} onClick={commands["Open project"]}>
          <FolderOpen />
          <span className="project-name" title={p.name}>
            {p.name}
          </span>
          <ChevronDown />
        </button>
        <span className="grow" />
        <button
          title="Commands (Ctrl K)"
          aria-label="Commands"
          onClick={() => {
            D("Commands");
            Q("");
          }}
        >
          <Search />
          <span>Commands</span> <kbd>Ctrl K</kbd>
        </button>
        <button title="Toggle theme" onClick={commands["Toggle theme"]}>
          <Sun />
        </button>
        <button
          title={"Account for " + session.username}
          aria-label={"Account for " + session.username}
          onClick={async () => {
            try {
              const quota = await api("/account/quota");
              I((old) => ({ ...old!, quota }));
              D("Account");
            } catch (e) {
              fail(e);
            }
          }}
        >
          <UserRound />
          <span>{session.username}</span>
        </button>
        {!mode && !diagram && (
          <button
            className="panel-toggle"
            title="Properties"
            aria-label="Properties"
            aria-expanded={drawer === "properties"}
            onClick={() =>
              setDrawer(drawer === "properties" ? "" : "properties")
            }
          >
            <PanelRight />
          </button>
        )}
      </header>
      <nav onClick={() => setDrawer("")}>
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
        <span role="status">{busy ? progress : status}</span>
      </nav>
      <article data-drawer={drawer}>
        {drawer && (
          <button
            className="drawer-dismiss"
            aria-label="Close panel"
            onClick={() => setDrawer("")}
          />
        )}
        <Explorer
          p={p}
          file={file}
          jobs={jobs}
          busy={busy}
          add={(test) => {
            setDrawer("");
            add(test);
          }}
          select={(f) => {
            setDrawer("");
            selectFile(f);
          }}
          inspect={(j) => {
            setDrawer("");
            inspect(j).catch(fail);
          }}
          retry={(job) => {
            setDrawer("");
            run(job.action, undefined, job);
          }}
        />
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
                  selectFile(f);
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
          <Results
            p={p}
            panel={panel}
            setPanel={P}
            log={log}
            wave={wave}
            net={net}
            waveSource={waveSource}
            metrics={metrics}
            snapshots={snapshots}
            problems={problems}
            outdated={outdated}
            jump={(issue) => selectFile(issue.file, issue)}
            technology={info.technology}
          />
        </section>
        {!mode && !diagram && (
          <Properties
            p={p}
            info={info}
            file={file}
            canvas={canvas}
            change={change}
            manage={manage}
          />
        )}
      </article>
      <footer>
        ● &nbsp; {busy ? "Processing" : "Local workspace"}
        {info.execution === "docker" && " · Docker"}
        {info.execution === "landlock" && " · Landlock"}{" "}
        <span className="grow" /> {file} &nbsp; · &nbsp; UTF-8 &nbsp; · &nbsp;{" "}
        {jobs.length} runs
      </footer>
      {dialog === "Account" ? (
        <AccountMenu
          quota={info.quota}
          name={p.name}
          busy={busy}
          close={() => D("")}
          leave={async () => {
            await pending.current;
            if (status === "Unsaved" || status === "Error") {
              try {
                await save();
              } catch {
                if (
                  !confirm("Save failed. Discard unsaved changes and sign out?")
                )
                  return;
              }
            }
            await signOut();
          }}
          jobs={jobs}
          removeRun={async (id) => {
            await api("/" + key + "/" + id, undefined, "DELETE");
            // A quota failure can leave unsaved edits. Keep the editor mounted.
            generation.current++;
            J((prev) => prev.filter((job) => job.id !== id));
            M(undefined);
            setLayout(undefined);
            R(undefined);
            W("");
            origin("");
            N("");
            G("");
            record("");
            snapshot({});
            show(false);
            screen("");
            D("");
          }}
          remove={async () => {
            await pending.current;
            await api("/" + key, undefined, "DELETE");
            sessionStorage.removeItem(projectKey);
            window.location.reload();
          }}
        />
      ) : (
        dialog && (
          <ProjectDialog
            dialog={dialog}
            close={() => D("")}
            info={info}
            save={save}
            open={open}
            commands={commands}
            query={query}
            setQuery={Q}
            busy={busy}
            fail={fail}
          />
        )
      )}
    </main>
  );
}
