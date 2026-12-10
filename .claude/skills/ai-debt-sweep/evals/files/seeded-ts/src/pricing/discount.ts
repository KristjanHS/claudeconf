import type { LineItem } from "../types.js";

export function discountFor(item: LineItem): number {
  const percent = item.coupon?.percent ?? 0;
  return (item.qty * item.price * percent) / 100;
}
