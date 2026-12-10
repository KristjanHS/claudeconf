import type { Order } from "../types.js";

export function validateOrder(order: Order, maxItems: number): string[] {
  const errors: string[] = [];
  if (order.items.length > 0) {
    for (const item of order.items) {
      if (item.qty <= 0) {
        if (item.price > 0) {
          errors.push(`${item.sku}: qty`);
        } else {
          for (const other of order.items) {
            if (other.sku === item.sku && other !== item) {
              if (other.qty > 0 || other.price > 0) {
                errors.push(`${item.sku}: dup`);
              } else if (other.coupon) {
                errors.push(`${item.sku}: coupon`);
              }
            }
          }
        }
      } else if (item.coupon) {
        if (item.coupon.percent > 100 || item.coupon.percent < 0) {
          errors.push(`${item.sku}: percent`);
        } else if (item.price === 0 && item.coupon.percent > 0) {
          errors.push(`${item.sku}: free`);
        }
      }
    }
    if (order.items.length > maxItems) {
      errors.push("too many items");
    }
  } else {
    errors.push("empty");
  }
  return errors;
}
