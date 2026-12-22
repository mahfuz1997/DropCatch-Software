import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The built console is committed to dropcatch/web/static, so installing DropCatch never needs Node.
export default defineConfig({
  base: "/static/",
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": new URL("./src", import.meta.url).pathname } },
  build: { outDir: "../dropcatch/web/static", emptyOutDir: true, chunkSizeWarningLimit: 2000, license: { fileName: "assets/licenses.md" } },
  server: { proxy: { "/api": "http://127.0.0.1:3000" } },
});
