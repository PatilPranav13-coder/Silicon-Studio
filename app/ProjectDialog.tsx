import { useState } from "react";
import { useAccount } from "./Account";
import { type Catalog } from "./studio";
export default function ProjectDialog({
  dialog,
  close,
  info,
  save,
  open,
  commands,
  query,
  setQuery,
  busy,
  fail,
}: {
  dialog: string;
  close: () => void;
  info: Catalog;
  save: () => Promise<void>;
  open: (id: string) => Promise<void>;
  commands: Record<string, () => void | Promise<void>>;
  query: string;
  setQuery: (query: string) => void;
  busy: boolean;
  fail: (error: unknown) => void;
}) {
  const { api } = useAccount();
  const [error, setError] = useState("");
  return (
    <div className="overlay" onClick={() => close()}>
      <div role="dialog" onClick={(e) => e.stopPropagation()}>
        <h4>
          {dialog}
          <button onClick={() => close()}>×</button>
        </h4>
        {dialog === "New project" ? (
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              const data = new FormData(e.currentTarget);
              try {
                await save();
                await open(
                  await api("/new", {
                    ...(info.examples[String(data.get("template"))] ??
                      info.demo),
                    name: String(data.get("name")),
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
                close();
              } catch (err) {
                setError(String(err));
              }
            }}
          >
            {error && <p role="alert">{error}</p>}
            <input
              autoFocus
              required
              maxLength={64}
              name="name"
              placeholder="Project name"
            />
            <select name="template">
              <option>4-bit Counter</option>
              {Object.keys(info.examples).map((name) => (
                <option key={name}>{name}</option>
              ))}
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
                close();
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
              onChange={(e) => setQuery(e.target.value)}
            />
            {Object.keys(commands)
              .filter((x) => x.toLowerCase().includes(query.toLowerCase()))
              .map((x) => (
                <button
                  key={x}
                  disabled={busy}
                  onClick={() => {
                    close();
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
  );
}
