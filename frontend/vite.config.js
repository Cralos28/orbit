import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Fixed file names, because web.py serves only the files it knows.
export default defineConfig({
  plugins: [react()],
  build: {
    outDir: "../static",
    emptyOutDir: true,
    modulePreload: { polyfill: false },
    rollupOptions: {
      output: { entryFileNames: "app.js", assetFileNames: "style[extname]" },
    },
  },
});
