import type { LineItem } from "../types.js";

export function lineTotal(item: LineItem): number {
  return (item.qty ?? 0) * item.price;
}
