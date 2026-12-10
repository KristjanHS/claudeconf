import type { Order } from "../types.js";

const saved: Order[] = [];

export async function persist(queue: Order[]): Promise<number> {
  saved.push(...queue);
  return saved.length;
}
