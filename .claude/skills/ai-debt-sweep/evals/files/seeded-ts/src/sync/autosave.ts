import type { Order } from "../types.js";
import { persist } from "./store.js";

export function autosave(queue: Order[]): number {
  persist(queue).catch((e: unknown) => console.error("autosave failed", e));
  return queue.length;
}
