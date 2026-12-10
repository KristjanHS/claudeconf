#!/usr/bin/env node
// ts-morph@28 (bundled TS 6) raw-LS refactor driver; ts-morph resolves from the pinned tool cache ($T), never the target.
// usage: node tsm-ls.cjs <tsconfig> <file> <l:c> <endL:c|-> [<refactor> <action>] [--rename NAME] [--dry]
const crypto = require("crypto");
const fs = require("fs");
const os = require("os");
const path = require("path");

function toolCache() {
  const lock = path.join(__dirname, "..", "tools", "package-lock.json");
  const hash = crypto.createHash("sha256").update(fs.readFileSync(lock)).digest("hex").slice(0, 12);
  const root = process.env.AI_DEBT_SWEEP_CACHE || path.join(os.homedir(), ".cache", "ai-debt-sweep");
  return path.join(root, `tools-${hash}`);
}

const cache = toolCache();
if (!fs.existsSync(path.join(cache, ".ok"))) {
  console.error(`ts-morph not provisioned: ${cache} (run census.py once)`);
  process.exit(1);
}
const { Project, ts } = require(path.join(cache, "node_modules", "ts-morph"));

const a = process.argv.slice(2);
const flags = new Set(["--dry"]);
const pos_ = a.filter((x, i) => !flags.has(x) && x !== "--rename" && a[i - 1] !== "--rename");
const [cfg, file, s, e, refactor, action] = pos_;
const dry = a.includes("--dry");
const rn = a.includes("--rename") ? a[a.indexOf("--rename") + 1] : null;
const project = new Project({ tsConfigFilePath: cfg });
const ls = project.getLanguageService().compilerObject;
const abs = path.resolve(file);
const sf = project.getSourceFileOrThrow(abs);
const pos = (x) => {
  const [l, c] = x.split(":").map(Number);
  return sf.compilerNode.getPositionOfLineAndCharacter(l - 1, c - 1);
};
const range = e && e !== "-" ? { pos: pos(s), end: pos(e) } : pos(s);
const prefs = { allowTextChangesInNewFiles: true, provideRefactorNotApplicableReason: true };
const diag = () => project.getPreEmitDiagnostics().length;
if (!refactor) {
  for (const r of ls.getApplicableRefactors(abs, range, prefs, undefined, undefined, true))
    for (const x of r.actions)
      if (!x.notApplicableReason) console.log(JSON.stringify({ refactor: r.name, action: x.name }));
  process.exit(0);
}
const before = diag();
const edits = ls.getEditsForRefactor(abs, ts.getDefaultFormatCodeSettings(), range, refactor, action, prefs);
if (!edits) {
  console.error("no edits");
  process.exit(1);
}
const applyChanges = (fileName, changes) =>
  (project.getSourceFile(fileName) ?? project.createSourceFile(fileName, "")).applyTextChanges(changes);
for (const fe of edits.edits) applyChanges(fe.fileName, fe.textChanges);
if (rn && edits.renameFilename && edits.renameLocation !== undefined) {
  const locs = ls.findRenameLocations(edits.renameFilename, edits.renameLocation, false, false, {}) ?? [];
  const byFile = new Map();
  for (const l of locs) {
    if (!byFile.has(l.fileName)) byFile.set(l.fileName, []);
    byFile.get(l.fileName).push({ span: l.textSpan, newText: rn });
  }
  for (const [f, ch] of byFile) applyChanges(f, ch);
}
const after = diag();
console.log(
  JSON.stringify({
    files: edits.edits.map((x) => path.relative(process.cwd(), x.fileName)),
    renamed: rn,
    errorsBefore: before,
    errorsAfter: after,
  }),
);
if (after > before) {
  console.error("refactor introduced type errors; nothing written");
  process.exit(2);
}
if (!dry) project.saveSync();
