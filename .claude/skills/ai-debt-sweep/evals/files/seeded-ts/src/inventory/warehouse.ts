import { stockLevel } from "./stock.js";

export function binFor(sku: string): string {
  return `bin-${sku}`;
}

export function needsRestock(sku: string): boolean {
  return stockLevel(sku) < 3;
}
