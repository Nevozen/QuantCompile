/// <reference types="vitest/config" />
import { appendFileSync, readFileSync } from "node:fs";
import { join } from "node:path";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const apiTarget = process.env.QUANTCOMPILE_API ?? "http://127.0.0.1:8765";

export default defineConfig({
  plugins: [
    react(),
    tailwindcss(),
    {
      name: "quantcompile-css-notice",
      apply: "build",
      writeBundle({ dir }) {
        // Vite collects JavaScript dependencies, not the generated stylesheet.
        const pkg = import.meta.resolve("tailwindcss/package.json");
        const { version } = JSON.parse(readFileSync(new URL(pkg), "utf8"));
        const license = readFileSync(new URL("LICENSE", pkg), "utf8");
        appendFileSync(
          join(dir ?? "dist", "third-party-notices.txt"),
          `\n## tailwindcss - ${version} (MIT)\n\n${license}\n`,
        );
      },
    },
  ],
  server: {
    host: "localhost",
    port: 5173,
    strictPort: true,
    proxy: {
      "/api": { target: apiTarget, changeOrigin: true },
    },
  },
  build: {
    license: { fileName: "third-party-notices.txt" },
    sourcemap: false,
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    restoreMocks: true,
  },
});
