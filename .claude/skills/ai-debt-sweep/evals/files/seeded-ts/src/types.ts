export interface LineItem {
  sku: string;
  qty: number;
  price: number;
  coupon?: { percent: number };
}

export interface Order {
  id: string;
  customer: string;
  items: LineItem[];
}

export interface AppConfig {
  maxItems: number;
}
