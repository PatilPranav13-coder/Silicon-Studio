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
  submitted?: number;
  action: string;
  id: string;
  status: string;
};
type Counts = {
  projects: number;
  bytes: number;
  active: number;
  hourly: number;
};
export type Quota = { usage: Counts; limits: Counts };
export function pendingJob(job: Job) {
  return job.status === "Queued" || job.status === "Running";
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
  admin: boolean;
  quota: Quota;
  execution: "trusted" | "landlock" | "docker" | "unavailable";
  trustedLocal: boolean;
  projects: Record<string, string>;
  tools: Record<string, string | null>;
  technology: string;
  demo: Project;
  examples: Record<string, Project>;
  sandbox: string;
};
