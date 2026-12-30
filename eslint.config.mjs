// ESLint for the shipped JavaScript: the editor panel (ES modules,
// loaded by the browser) and the node scripts (CommonJS harnesses).
// No build step exists — ESLint is style and hygiene only, and the one
// house rule that matters is the 4-space indent (AGENTS.md).
import stylistic from "@stylistic/eslint-plugin";

const stylisticRules = {
  "@stylistic/indent": ["error", 4, { SwitchCase: 1 }],
  "@stylistic/semi": ["error", "always"],
  "@stylistic/comma-dangle": ["error", "only-multiline"],
};

export default [
  {
    ignores: ["node_modules/", ".venv/", ".venv-test/"],
  },
  {
    files: ["custom_components/**/editor_panel/**/*.js"],
    plugins: { "@stylistic": stylistic },
    languageOptions: { ecmaVersion: "latest", sourceType: "module" },
    rules: stylisticRules,
  },
  {
    files: ["scripts/**/*.js"],
    plugins: { "@stylistic": stylistic },
    languageOptions: { ecmaVersion: "latest", sourceType: "commonjs" },
    rules: stylisticRules,
  },
];
