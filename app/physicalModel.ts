import type { Checks } from "./Signoff";
import type { Project } from "./studio";
export const defaults = {
  signoff: false,
  tapeout: false,
  activity: 0.1,
  dropLimit: 5,
  padPF: 0.28,
  pdk: "nangate45",
  clocked: true,
  utilization: 35,
  density: 60,
  margin: 4,
  width: 0,
  height: 0,
  aspect: 1,
};
export type Settings = typeof defaults;
export type Layer = {
  name: string;
  number: string;
  polygons: number[][];
  omitted: boolean;
};
export type Cell = [string, string, number, number, number, number];
type Stage = {
  rows: number[][];
  pins: [string, number, number][];
  cells: Cell[];
  width: number;
  height: number;
};
export type Layout = {
  checks?: Checks;
  platform: string;
  revision: string;
  top: string;
  dbu: number;
  stages: Record<string, Stage>;
  stats: Record<string, number>;
  clocked: boolean;
  congestion: { layer: string; usage: string; overflow: string }[];
  hierarchy: string[];
  layers: Layer[];
  job: string;
  signature: string;
};
export function revision(p: Project) {
  return JSON.stringify([
    p.top,
    Object.entries(p.files).filter(([f]) => !p.tests.includes(f)),
    p.period ?? 10,
    p.clock ?? "clk",
    { ...defaults, ...p.physical },
  ]);
}
