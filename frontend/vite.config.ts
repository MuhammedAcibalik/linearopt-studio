import path from "node:path";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { loadEnv } from "vite";
import { defineConfig } from "vitest/config";
import { resolveBackendUrl } from "./src/lib/env.ts";

export default defineConfig(({ command, mode, isPreview }) => {
  const { VITE_BACKEND_URL } = loadEnv(mode, import.meta.dirname, "VITE_");
  const development = command === "serve" && !isPreview &&
    (mode === "development" || mode === "test");
  const backendUrl = resolveBackendUrl(VITE_BACKEND_URL, development);

  return {
    plugins: [react(), tailwindcss()],
    envPrefix: [],
    define: { "import.meta.env.VITE_BACKEND_URL": JSON.stringify(backendUrl) },
    resolve: {
      alias: {
        "@": path.resolve(import.meta.dirname, "./src"),
      },
    },
    server: {
      host: "127.0.0.1",
      port: 3000,
      strictPort: true,
    },
    preview: {
      host: "127.0.0.1",
      port: 3000,
      strictPort: true,
    },
    build: {
      outDir: "build",
      sourcemap: false,
      emptyOutDir: true,
      rolldownOptions: {
        output: {
          manualChunks(id) {
            if (id.includes("node_modules/@clerk/localizations/") || id.endsWith("/src/components/auth/clerk-tr.ts")) {
              return "clerk-tr";
            }
            if (id.includes("node_modules/@clerk")) {
              return "vendor-clerk";
            }
            if (id.includes("node_modules/react-router") || id.includes("node_modules/@tanstack")) {
              return "vendor-app";
            }
            if (id.includes("node_modules/lucide-react/")) {
              return "icons";
            }
            if (
              id.includes("node_modules/react/") ||
              id.includes("node_modules/react-dom/")
            ) {
              return "vendor-react";
            }
            return undefined;
          },
        },
      },
    },
    test: {
      environment: "jsdom",
      include: ["src/**/*.test.{ts,tsx}"],
      globals: false,
    },
  };
});
