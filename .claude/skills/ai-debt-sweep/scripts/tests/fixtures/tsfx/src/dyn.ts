export function handle(req: string, opts?: { warn?: boolean }): string {
  return req + String(opts?.warn);
}
