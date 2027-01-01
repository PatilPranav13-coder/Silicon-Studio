import { createContext, useContext, useState, useEffect, useRef } from "react";
import {
  Cpu,
  LockKeyhole,
  UserRound,
  LogOut,
  ArrowRight,
  Trash2,
  X,
} from "lucide-react";
import type { Job, Project, Quota } from "./studio";

type Session = { id: string; username: string; csrf: string; admin: boolean };
type Connection = {
  session: Session;
  api: (path?: string, body?: Project, method?: string) => Promise<any>;
  signOut: () => Promise<void>;
};
const Context = createContext<Connection | null>(null);
export function useAccount() {
  return useContext(Context)!;
}

function SignIn({
  ready,
  signup,
  message,
}: {
  ready: (s: Session) => void;
  signup: boolean;
  message: string;
}) {
  const [create, toggle] = useState(false);
  const [error, report] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <main className="account-page">
      <div className="account-box">
        <div className="account-brand">
          <Cpu className="brand" /> Silicon Studio
        </div>
        <h1>{create ? "Create your workspace" : "Sign in"}</h1>
        <p>
          {create
            ? "Your designs and run history are private to this account."
            : "Open your projects on this Studio server."}
        </p>
        <form
          key={String(create)}
          onSubmit={async (event) => {
            event.preventDefault();
            const form = new FormData(event.currentTarget);
            setBusy(true);
            try {
              const r = await fetch(
                "/api/auth/" + (create ? "register" : "login"),
                {
                  method: "POST",
                  headers: { "Content-Type": "application/json" },
                  body: JSON.stringify(Object.fromEntries(form)),
                },
              );
              const data = await r.json();
              if (!r.ok) throw Error(data.detail || "Cannot sign in");
              ready(data);
            } catch (e) {
              report(e instanceof Error ? e.message : "Could not reach Studio");
            } finally {
              setBusy(false);
            }
          }}
        >
          <label>
            Username
            <input
              required
              autoFocus
              name="username"
              autoComplete="username"
              minLength={3}
              maxLength={32}
              pattern={"[a-zA-Z0-9][a-zA-Z0-9_\\-]{2,31}"}
              title="Use 3–32 letters, numbers, underscores or hyphens"
            />
          </label>
          <label>
            Password
            <input
              type="password"
              name="password"
              required
              autoComplete={create ? "new-password" : "current-password"}
              minLength={12}
              maxLength={256}
            />
          </label>
          {create && (
            <p className="account-hint">
              Use at least 12 characters for your password.
            </p>
          )}
          {(error || message) && (
            <p className="account-error" role="alert">
              {error || message}
            </p>
          )}
          <button className="primary" disabled={busy}>
            {busy ? "Connecting…" : create ? "Create account" : "Sign in"}
            <ArrowRight />
          </button>
        </form>
        {signup && (
          <button
            className="switch-account"
            disabled={busy}
            onClick={() => {
              toggle(!create);
              report("");
            }}
          >
            {create ? "Back to sign in" : "Create account"}
          </button>
        )}
        <div className="local-note">
          <LockKeyhole />
          {location.protocol === "https:"
            ? "Secure connection"
            : "Local workspace"}
        </div>
      </div>
    </main>
  );
}

export function AccountGate({ children }: { children: React.ReactNode }) {
  const [session, setSession] = useState<Session | null>();
  const [message, setMessage] = useState("");
  const [signup, setSignup] = useState(false);
  const revision = useRef(0);
  useEffect(() => {
    let active = true;
    const check = async () => {
      const id = ++revision.current;
      try {
        const r = await fetch("/api/auth/session", { cache: "no-store" });
        if (!active || id !== revision.current) return;
        if (r.status === 401) {
          setSignup(r.headers.get("X-Studio-Signup") === "1");
          setSession(null);
          return;
        }
        if (!r.ok) throw Error();
        const data = await r.json();
        if (active && id === revision.current) {
          setSignup(r.headers.get("X-Studio-Signup") === "1");
          setSession((prev) => (prev?.csrf === data.csrf ? prev : data));
          setMessage("");
        }
      } catch {
        if (active && id === revision.current) {
          setSession((prev) => prev ?? null);
          setMessage("Studio API unavailable. Check the server and try again.");
        }
      }
    };
    const changed = (event: StorageEvent) => {
      if (event.key === "studio-session") window.location.reload();
    };
    void check();
    window.addEventListener("storage", changed);
    window.addEventListener("focus", check);
    window.addEventListener("pageshow", check);
    const timer = window.setInterval(check, 60000);
    return () => {
      active = false;
      window.removeEventListener("storage", changed);
      window.removeEventListener("focus", check);
      window.removeEventListener("pageshow", check);
      clearInterval(timer);
    };
  }, []);
  function change(next: Session | null) {
    revision.current++;
    setSession(next);
    setMessage("");
    // Signal other tabs without putting credentials or session IDs in storage.
    localStorage.setItem("studio-session", String(Date.now()));
  }
  if (session === undefined)
    return <main className="account-page">Opening Silicon Studio…</main>;
  if (!session)
    return <SignIn ready={change} message={message} signup={signup} />;

  const api: Connection["api"] = async (
    path = "",
    body,
    method = body ? "PUT" : "GET",
  ) => {
    const r = await fetch("/api" + path, {
      method,
      cache: "no-store",
      headers: {
        "X-Studio-CSRF": session.csrf,
        ...(body ? { "Content-Type": "application/json" } : {}),
      },
      body: body ? JSON.stringify(body) : undefined,
    });
    if (!r.ok) {
      const data = await r.json().catch(() => ({}));
      if (
        r.status === 401 ||
        (r.status === 403 && data.detail?.startsWith("Session changed"))
      ) {
        revision.current++;
        setSession((old) => (old?.csrf === session.csrf ? null : old));
      }
      throw Error(data.detail || "Studio request failed (" + r.status + ")");
    }
    return r.json();
  };
  async function signOut() {
    await api("/auth/logout", undefined, "POST");
    change(null);
  }
  return (
    <Context.Provider key={session.csrf} value={{ session, api, signOut }}>
      {children}
    </Context.Provider>
  );
}

export function AccountMenu({
  quota,
  close,
  leave,
  remove,
  jobs,
  removeRun,
  busy,
  name,
}: {
  quota: Quota;
  close: () => void;
  leave: () => Promise<void>;
  remove: () => Promise<void>;
  jobs: Job[];
  removeRun: (id: string) => Promise<void>;
  busy: boolean;
  name: string;
}) {
  const { session } = useAccount();
  const [error, report] = useState("");
  const [working, wait] = useState(false);
  const [selected, select] = useState("");
  async function act(fn: () => Promise<void>) {
    wait(true);
    try {
      await fn();
    } catch (e) {
      report(String(e));
    } finally {
      wait(false);
    }
  }
  const rows = {
    projects: "Projects",
    bytes: "Storage",
    active: "Running and queued",
    hourly: "Jobs in the past hour",
  };
  return (
    <div className="overlay" onClick={close}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Account"
        className="account-menu"
        onClick={(e) => e.stopPropagation()}
      >
        <h4>
          <UserRound />
          {session.username} <span className="grow" />
          <button aria-label="Close account" onClick={close}>
            <X />
          </button>
        </h4>
        <p>{session.admin ? "Administrator" : "Member"} · Resource usage</p>
        {(Object.keys(rows) as (keyof Quota["usage"])[]).map((k) => {
          const value = quota.usage[k],
            limit = quota.limits[k];
          const count =
            k === "bytes"
              ? (value / 1048576).toFixed(2) + " / " + limit / 1048576 + " MiB"
              : value + " / " + limit;
          return (
            <div className="usage-row" key={k}>
              <span>{rows[k]}</span>
              <b>{count}</b>
              <progress value={value} max={limit} />
            </div>
          );
        })}
        {error && (
          <p role="alert" className="account-error">
            {error}
          </p>
        )}
        {jobs.length > 0 && (
          <div className="clear-run">
            <select
              aria-label="Run to delete"
              disabled={busy || working}
              value={selected}
              onChange={(e) => select(e.target.value)}
            >
              <option value="">Select a run to delete…</option>
              {jobs.map((j) => (
                <option key={j.id} value={j.id}>
                  {j.action} · {j.status} · {j.id.slice(0, 8)}
                </option>
              ))}
            </select>
            <button
              disabled={busy || working || !selected}
              aria-label="Delete selected run"
              title="Delete selected run"
              onClick={() => {
                if (
                  confirm(
                    "Delete this run, its saved inputs and outputs? Gate tests using this layout will lose their reference.",
                  )
                )
                  void act(() => removeRun(selected));
              }}
            >
              <Trash2 />
            </button>
          </div>
        )}
        <button
          disabled={busy || working}
          className="remove-project"
          onClick={() => {
            if (
              confirm(
                "Permanently delete “" + name + "” and its entire run history?",
              )
            )
              void act(remove);
          }}
        >
          <Trash2 />
          Delete current project
        </button>
        <button
          className="primary"
          disabled={working}
          onClick={() => void act(leave)}
        >
          <LogOut />
          Sign out
        </button>
      </div>
    </div>
  );
}
