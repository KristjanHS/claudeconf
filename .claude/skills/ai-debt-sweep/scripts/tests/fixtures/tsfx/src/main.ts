import { load, render } from "./knobs.js";
import { handle } from "./dyn.js";
import { mk } from "./x.test-helpers.js";

declare const db: { from(t: string): { delete(): { eq(c: string, v: string): Promise<void>; in(c: string, v: string[]): Promise<void> } } };
declare function chunk<T>(xs: T[]): T[][];

export const FEATURE_ENABLED = true;

export async function main(ids: string[], el: HTMLElement | null): Promise<string> {
  for (const part of chunk(ids)) {
    await db.from("t").delete().in("id", part);
  }
  for (const id of new Set(ids)) {
    await db.from("t").delete().eq("id", id);
  }
  const node = el!;
  const n = mk() as number;
  return load("a") + load("b") + render() + handle("x") + String(node) + String(n) + String(FEATURE_ENABLED);
}
