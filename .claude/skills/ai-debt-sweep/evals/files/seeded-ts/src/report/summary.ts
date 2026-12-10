import type { Order } from "../types.js";
import { lineTotal } from "../pricing/total.js";
import { discountFor } from "../pricing/discount.js";
import { formatMoney } from "./format.js";
import { padLabel } from "./pad.js";

export function summarize(order: Order): string {
  const header = `Order ${order.id}`;
  let cents = 0;
  for (const item of order.items) {
    cents += lineTotal(item) - discountFor(item);
  }
  return padLabel(order.customer, 20) + formatMoney(cents);
}
