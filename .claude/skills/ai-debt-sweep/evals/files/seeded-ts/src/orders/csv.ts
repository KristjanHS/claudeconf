import type { Order } from "../types.js";

export function ordersToCsv(orders: Order[]): string {
  const rows: string[] = ["id,customer,items"];
  for (const order of orders) {
    const cells = [order.id, order.customer, String(order.items.length)];
    const escaped = cells.map((cell) => {
      if (cell.includes(",") || cell.includes('"') || cell.includes("\n")) {
        return `"${cell.replaceAll('"', '""')}"`;
      }
      return cell;
    });
    rows.push(escaped.join(","));
  }
  return rows.join("\n");
}
