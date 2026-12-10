// KEEP rules of references/tools-typescript.md §ESLint census; census.py copies this next to a node_modules link.
// max-lines-per-function@0 is the function index (name + range) census.py resolves symbols from, never a finding.
import tseslint from "typescript-eslint";
import sonarjs from "eslint-plugin-sonarjs";
import unicorn from "eslint-plugin-unicorn";
import e18e from "@e18e/eslint-plugin";
import comments from "@eslint-community/eslint-plugin-eslint-comments";

const ROOT = process.env.CENSUS_ROOT;
if (!ROOT) throw new Error("CENSUS_ROOT must name the target repo root");

const plugins = { "@typescript-eslint": tseslint.plugin, sonarjs, unicorn, e18e, "@eslint-community/eslint-comments": comments };
const TS = ["**/*.{ts,tsx,mts,cts}"];
const JS = ["**/*.{js,jsx,mjs,cjs}"];

const untyped = {
  "max-lines-per-function": ["warn", { max: 0, skipBlankLines: false, skipComments: false }],
  "sonarjs/cognitive-complexity": ["warn", 15],
  "sonarjs/no-identical-functions": ["warn", 3],
  "sonarjs/no-duplicated-branches": "warn",
  "sonarjs/no-gratuitous-expressions": "warn",
  "no-unreachable": "warn",
  "no-constant-condition": "warn",
  "no-constant-binary-expression": "warn",
  "unicorn/prefer-array-find": "warn",
  "unicorn/prefer-includes": "warn",
  "unicorn/no-static-only-class": "warn",
  "unicorn/no-useless-override": "warn",
  "e18e/prefer-object-has-own": "warn",
  "e18e/ban-dependencies": "warn",
  "@eslint-community/eslint-comments/require-description": "warn",
};

const typed = {
  "@typescript-eslint/no-unnecessary-condition": "warn",
  "@typescript-eslint/no-unnecessary-type-assertion": "warn",
  "@typescript-eslint/no-unnecessary-type-conversion": "warn",
  "@typescript-eslint/no-unnecessary-boolean-literal-compare": "warn",
  "@typescript-eslint/no-unnecessary-template-expression": "warn",
  "@typescript-eslint/prefer-string-starts-ends-with": "warn",
  "@typescript-eslint/prefer-find": "warn",
  "@typescript-eslint/no-shadow": ["warn", { ignoreOnInitialization: true }],
  "@typescript-eslint/no-deprecated": "warn",
  "@typescript-eslint/no-floating-promises": "warn",
  "@typescript-eslint/no-misused-promises": "warn",
  "@typescript-eslint/no-extraneous-class": "warn",
  "@typescript-eslint/no-unnecessary-type-parameters": "warn",
  "@typescript-eslint/no-unnecessary-type-arguments": "warn",
  "@typescript-eslint/no-unnecessary-type-constraint": "warn",
  "@typescript-eslint/no-useless-default-assignment": "warn",
};

export default [
  {
    basePath: ROOT,
    ignores: [
      "**/node_modules/**", "**/dist/**", "**/coverage/**", "**/.stryker-tmp*/**", "**/reports/**", "**/.claude/**",
      "**/archive/**", "**/*.test.*", "**/*.test-helpers.*", "**/test-helpers.*", "**/__mocks__/**", "**/*.min.js",
      "**/*.d.ts",
    ],
  },
  { basePath: ROOT, files: [...TS, ...JS], plugins, linterOptions: { reportUnusedDisableDirectives: "off" } },
  {
    basePath: ROOT,
    files: TS,
    languageOptions: { parser: tseslint.parser, parserOptions: { projectService: true, tsconfigRootDir: ROOT } },
    rules: { ...untyped, ...typed },
  },
  { basePath: ROOT, files: JS, rules: untyped },
];
