import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// `npm run dev` serves the app and forwards API calls to the Compose stack.
const COMPOSE_ORIGIN = "http://127.0.0.1:8080";
// The CSP allows fonts from this site only (font-src 'self' in default.conf),
// so fonts stay files instead of being inlined into the CSS as data: URLs.
const FONT_FILE = /\.woff2?$/;

export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/api": COMPOSE_ORIGIN } },
  build: { assetsInlineLimit: (file) => (FONT_FILE.test(file) ? false : undefined) },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["src/test-setup.ts"],
    include: ["src/**/*.test.{ts,tsx}"],
    coverage: {
      provider: "v8",
      // Count every source file, including ones no test imports.
      include: ["src/**/*.{ts,tsx}"],
      exclude: ["src/**/*.test.{ts,tsx}", "src/test-setup.ts", "src/test-utils.tsx"],
      reporter: ["text", "json-summary"],
    },
  },
});
