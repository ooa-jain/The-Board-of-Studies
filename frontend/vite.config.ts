import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import path from "node:path";

// One bundle for the portal's pages: app/static/dist/skill-loader.{js,css}.
// The portal is Flask with plain JavaScript; the bundle puts window.SkillLoader
// on the page, and stage.js mounts the React loader through it.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": path.resolve(__dirname, "src") } },
  define: { "process.env.NODE_ENV": JSON.stringify("production") },
  build: {
    outDir: path.resolve(__dirname, "../app/static/dist"),
    emptyOutDir: true,
    cssCodeSplit: false,
    lib: {
      entry: path.resolve(__dirname, "src/skill-loader.tsx"),
      name: "SkillLoaderBundle",
      formats: ["iife"],
      fileName: () => "skill-loader.js",
    },
    rollupOptions: { output: { assetFileNames: "skill-loader[extname]" } },
  },
});
