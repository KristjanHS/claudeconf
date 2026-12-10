import { toCents } from "../util/money.js";

export function migratePrices(prices: number[]): number[] {
  return prices.map((p) => toCents(p));
}
