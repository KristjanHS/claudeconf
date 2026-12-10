export async function viaDynamic(): Promise<string> {
  const { handle } = await import("./dyn.js");
  return handle("y", { warn: true });
}
