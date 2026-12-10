import type { Order } from "../types.js";

export function reportToCsv(entries: Order[]): string {
  const lines: string[] = ["id,customer,items"];
  for (const entry of entries) {
    const fields = [entry.id, entry.customer, String(entry.items.length)];
    const quoted = fields.map((field) => {
      if (field.includes(",") || field.includes('"') || field.includes("\n")) {
        return `"${field.replaceAll('"', '""')}"`;
      }
      return field;
    });
    lines.push(quoted.join(","));
  }
  return lines.join("\n");
}
