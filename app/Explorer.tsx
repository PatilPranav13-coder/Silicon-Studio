import { Fragment } from "react";
import {
  Boxes,
  History,
  FileCode2,
  CircuitBoard,
  ChevronDown,
  Plus,
  Network,
} from "lucide-react";
import type { Job, Project } from "./studio";

export default function Explorer({
  p,
  file,
  jobs,
  busy,
  add,
  select,
  inspect,
  retry,
}: {
  p: Project;
  file: string;
  jobs: Job[];
  busy: boolean;
  add: (test: boolean) => void;
  select: (filename: string) => void;
  inspect: (job: Job) => void;
  retry: (job: Job) => void;
}) {
  const files = Object.keys(p.files);
  return (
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
                  select(f);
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
              select(f);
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
        <Fragment key={j.id}>
          <button
            disabled={busy}
            title={
              (j.started
                ? new Date(j.started * 1000).toLocaleString() + " · "
                : "") + j.id
            }
            onClick={() => inspect(j)}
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
                  j.status === "Failed" || j.status === "Interrupted"
                    ? "salmon"
                    : j.review
                      ? "orange"
                      : "var(--accent)",
              }}
            >
              {j.review ? "Review" : j.status}
            </small>
          </button>
          {(j.status === "Interrupted" || j.status === "Failed") && (
            <button
              className="retry-run"
              disabled={busy}
              onClick={() => retry(j)}
              title="Run the saved inputs without replacing current edits"
            >
              Retry {j.action} · {j.id.slice(0, 6)}
            </button>
          )}
        </Fragment>
      ))}
    </aside>
  );
}
