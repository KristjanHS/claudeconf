// ai-debt-sweep bundled dependency-cruiser census config.
// Universal rules only, no project layering knowledge. census.py runs it from the target root and reads
// `summary.violations`, never the exit code (`-T json` exits 0 on errors, C-B4d).
const fs = require("node:fs");

module.exports = {
  forbidden: [
    { name: "import-cycle", severity: "error", from: {}, to: { circular: true, viaOnly: { dependencyTypesNot: ["type-only"] } } },
    { name: "import-cycle-type-only", severity: "info", from: {}, to: { circular: true } },
    { name: "barrel-import", severity: "info", from: {}, to: { path: "(^|/)index\\.[cm]?[jt]sx?$", dependencyTypesNot: ["npm", "npm-dev", "core"] } },
    { name: "internal-module-reach", severity: "info", from: { path: "^(.+)/[^/]+$" }, to: { path: "/_[^/]+$", pathNot: "^$1/" } },
    {
      name: "layering-heuristic",
      severity: "info",
      comment: "core/domain code reaching IO; precision-sample before acting",
      from: { path: "(^|/)(core|domain|model|entities|logic)/" },
      to: {
        path: "((^|/)(io|infra|adapters?|db|database|http|api|clients?)/)|^(node:)?(fs|fs/promises|http|https|net|child_process)$|(^|/)node_modules/(pg|mysql2|axios|node-fetch|undici|@supabase/[^/]+|better-sqlite3|redis|ioredis)/",
      },
    },
  ],
  options: {
    doNotFollow: { path: "node_modules" },
    tsPreCompilationDeps: true,
    ...(fs.existsSync("tsconfig.json") ? { tsConfig: { fileName: "tsconfig.json" } } : {}),
    exclude: { path: "(^|/)(node_modules|dist|build|coverage|archive)/" },
  },
};
