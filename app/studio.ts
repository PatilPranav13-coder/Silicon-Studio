import type { Settings } from "./physicalModel";
import type { Gate } from "./Logic";
export type Project = {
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
export type Job = {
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
export async function api(path = "", body?: Project, method = "PUT") {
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
export function signature(project: Project) {
  return JSON.stringify([
    project.top,
    project.bench,
    project.tests,
    project.files,
  ]);
}
export type Metrics = {
  area: number;
  power: number;
  slack: number;
  period: number;
  clock: string;
  net: string;
  report: string;
};
export type Catalog = {
  execution: "trusted" | "landlock" | "docker" | "unavailable";
  trustedLocal: boolean;
  projects: Record<string, string>;
  tools: Record<string, string | null>;
  technology: string;
  demo: Project;
  examples: Record<string, Project>;
  sandbox: string;
};
