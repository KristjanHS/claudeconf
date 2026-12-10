import type { Order } from "./types.js";
import { scheduleFlush } from "./sync/flush.js";
import { autosave } from "./sync/autosave.js";
import { loadConfig } from "./config/load.js";
import { validateOrder } from "./orders/validate.js";
import { ordersToCsv } from "./orders/csv.js";
import { reportToCsv } from "./report/csv.js";
import { summarize } from "./report/summary.js";
import { needsRestock } from "./inventory/warehouse.js";
import { Ledger } from "./inventory/ledger.js";
import { StringUtils } from "./util/strings.js";
import { toCents } from "./util/money.js";

export function run(raw: string, orders: Order[]): string[] {
  const config = loadConfig(raw);
  const ledger = Ledger.empty();
  const out: string[] = [];
  for (const order of orders) {
    out.push(...validateOrder(order, config.maxItems), summarize(order));
    ledger.add(StringUtils.slug(order.customer));
    if (order.items.length > 0 && needsRestock(order.items[0].sku)) {
      out.push(StringUtils.title(order.id));
    }
  }
  if (orders.length > 1) scheduleFlush(orders);
  else autosave(orders);
  out.push(ordersToCsv(orders), reportToCsv(orders), String(toCents(1.5)));
  return out;
}
