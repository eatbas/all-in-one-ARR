import { readFileSync } from "node:fs"
import path from "node:path"
import { defineConfig } from "vitest/config"
import react from "@vitejs/plugin-react"
import tailwindcss from "@tailwindcss/vite"

// Single source of truth for the displayed app version: package.json (kept in
// step with the backend pyproject.toml version and the published Docker tag).
const { version: appVersion } = JSON.parse(
  readFileSync(path.resolve(__dirname, "./package.json"), "utf-8"),
) as { version: string }

// https://vite.dev/config/
export default defineConfig({
  define: {
    __APP_VERSION__: JSON.stringify(appVersion),
  },
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  server: {
    proxy: {
      "/api": "http://localhost:3223",
      "/webhook": "http://localhost:3223",
    },
  },
  test: {
    globals: true,
    environment: "jsdom",
    setupFiles: ["./src/shared/test/setup.ts"],
    clearMocks: true,
    restoreMocks: true,
    // Vitest's default of 5 s suits an idle machine. Rendering a whole page is
    // CPU work: the slowest test needs about 3 s here and took over 7 s on a
    // busy machine. A test that is stopped keeps clicking and breaks the next.
    testTimeout: 15_000,
    coverage: {
      provider: "v8",
      reporter: ["text", "html", "lcov"],
      include: ["src/**/*.{ts,tsx}"],
      // main.tsx is the DOM bootstrap (the analogue of the backend's excluded
      // `if __name__ == "__main__"` block); test scaffolding is not product code.
      exclude: [
        "src/main.tsx",
        "src/shared/test/**",
        "src/**/*.test.{ts,tsx}",
        "src/**/*.d.ts",
      ],
      thresholds: {
        // Shorthand: statements, branches, functions, and lines must all be 100%.
        100: true,
      },
    },
  },
})
