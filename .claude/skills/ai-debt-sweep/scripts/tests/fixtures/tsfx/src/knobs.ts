export function load(path: string, retries = 3): string {
  return path + String(retries);
}
export function render({ title, width }: { title: string; width?: number } = { title: "x" }): string {
  return title + String(width);
}
