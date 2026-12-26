import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { createHash } from "node:crypto";
import { readdirSync, readFileSync } from "node:fs";
import { defineConfig } from "vite";

// The themes' files keep their names. This mark of what is in them goes behind their address, so after an update the window
// can't go on using the ones it has kept.
const themes = new URL("./public/themes/", import.meta.url), mark = createHash("sha256");
for (const f of readdirSync(themes).filter((f) => /\.(css|webp)$/.test(f)).sort()) mark.update(f).update(readFileSync(new URL(f, themes)));

// The built console is committed to dropcatch/web/static, so installing DropCatch never needs Node.
export default defineConfig({
  base: "/static/",
  plugins: [react(), tailwindcss()],
  define: { "import.meta.env.THEMES": JSON.stringify(mark.digest("hex").slice(0, 10)) },
  resolve: { alias: { "@": new URL("./src", import.meta.url).pathname } },
  build: { outDir: "../dropcatch/web/static", emptyOutDir: true, chunkSizeWarningLimit: 2000, license: { fileName: "assets/licenses.md" } },
  server: { proxy: { "/api": "http://127.0.0.1:3000" } },
});
