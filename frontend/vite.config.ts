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
    optimizeDeps: { include: ["zod/mini"] },
    envPrefix: [],
    define: {
      "import.meta.env.VITE_BACKEND_URL": JSON.stringify(backendUrl),
      "import.meta.env.VITE_LINEAROPT_BUILD": JSON.stringify(development ? process.env.LINEAROPT_LOCAL_BUILD ?? "" : ""),
    },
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
          codeSplitting: {
            groups: [
              { name: "clerk-tr", test: /node_modules\/@clerk\/localizations\/|\/src\/components\/auth\/clerk-tr\.ts$/, priority: 3 },
              { name: "vendor-ui", test: /node_modules\/(?:@clerk\/|react-router\/|@tanstack\/|lucide-react\/)/, priority: 2 },
              { name: "vendor-react", test: /node_modules\/(?:react\/|react-dom\/)/, priority: 1 },
              { name: "workspace",
                test: /\/src\/(?:pages\/(?!Landing)[^/]+|components\/(?:JobsTable|StatusBadge|PartFileInput|DirectoryPagination|CuttingPattern|MobileNavigation))\.tsx$/,
                includeDependenciesRecursively: false },
            ],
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
