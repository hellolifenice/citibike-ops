import { defineConfig } from "vite";
// base "./" so the built site works from any sub-path, e.g. https://<user>.github.io/citibike-ops/
export default defineConfig({ base: "./", build: { outDir: "dist", emptyOutDir: true, chunkSizeWarningLimit: 1500 } });
