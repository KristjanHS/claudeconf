import type { AppConfig } from "../types.js";
import { DEFAULTS } from "./defaults.js";

export function loadConfig(raw: string): AppConfig {
  const parsed = JSON.parse(raw) as AppConfig;
  return { ...DEFAULTS, ...parsed };
}
