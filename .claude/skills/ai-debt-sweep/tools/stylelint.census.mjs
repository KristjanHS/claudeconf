// ai-debt-sweep bundled stylelint census config; run with --config-basedir <tool cache>.
export default {
  plugins: ["stylelint-declaration-strict-value"],
  rules: {
    "no-duplicate-selectors": true,
    "declaration-block-no-duplicate-properties": true,
    "declaration-block-no-redundant-longhand-properties": true,
    "scale-unlimited/declaration-strict-value": [["/color$/", "font-size"], { ignoreValues: ["inherit", "transparent", "currentColor", "none", "initial", "unset"] }],
  },
};
