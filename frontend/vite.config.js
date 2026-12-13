import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// In development the UI runs on :5173 and forwards API calls to the FastAPI app on :8000.
// In production FastAPI serves the built files itself (see backend/app/main.py).
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: {
      "/api": "http://localhost:8000",
      "/verify/trust-anchors.json": "http://localhost:8000",
    },
  },
  build: { outDir: "dist", sourcemap: false },
});
