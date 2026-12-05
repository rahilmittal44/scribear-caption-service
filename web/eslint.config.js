import js from "@eslint/js";
import reactHooks from "eslint-plugin-react-hooks";
import tseslint from "typescript-eslint";

export default tseslint.config(
  { ignores: ["dist", "coverage", "playwright-report", "test-results"] },
  js.configs.recommended,
  tseslint.configs.strictTypeChecked,
  tseslint.configs.stylisticTypeChecked,
  reactHooks.configs.flat.recommended,
  {
    languageOptions: {
      parserOptions: { projectService: true, tsconfigRootDir: import.meta.dirname },
    },
    // The same limits Ruff enforces on the backend (see ruff.toml).
    rules: {
      complexity: ["error", 10],
      "max-params": ["error", 5],
      "max-depth": ["error", 4],
      // Numbers read naturally in messages such as "6 min ago".
      "@typescript-eslint/restrict-template-expressions": ["error", { allowNumber: true }],
      // `text || fallback` deliberately treats an empty string as missing.
      "@typescript-eslint/prefer-nullish-coalescing": [
        "error",
        { ignorePrimitives: { string: true } },
      ],
    },
  },
  { files: ["eslint.config.js"], extends: [tseslint.configs.disableTypeChecked] },
  {
    // A classic script that runs before the app, so it stays plain JavaScript.
    files: ["public/theme.js"],
    extends: [tseslint.configs.disableTypeChecked],
    languageOptions: {
      sourceType: "script",
      globals: { document: "readonly", localStorage: "readonly", matchMedia: "readonly" },
    },
  },
);
