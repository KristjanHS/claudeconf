export const DARK_MODE = false;
export function load(el: HTMLElement | null): string {
  return String(el!);
}
function paint(on: boolean): string {
  return on ? "a" : "b";
}
export const view = (): string => paint(true) + paint(false);
