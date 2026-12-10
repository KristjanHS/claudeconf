import type { Order } from "../types.js";
import { persist } from "./store.js";

export function scheduleFlush(queue: Order[]): number {
  persist(queue);
  return queue.length;
}
