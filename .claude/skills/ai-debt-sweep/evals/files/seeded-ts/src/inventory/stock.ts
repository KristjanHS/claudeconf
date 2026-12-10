import { binFor } from "./warehouse.js";

const onHand = new Map<string, number>([["bin-a1", 2], ["bin-b2", 9]]);

export function stockLevel(sku: string): number {
  return onHand.get(binFor(sku)) ?? 0;
}
