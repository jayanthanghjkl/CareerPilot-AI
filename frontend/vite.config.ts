import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The browser only ever talks to this Vite origin (relative URLs).
// Vite proxies /api -> backend:8000 and /mock-careers -> mock app:8001
// server-side, so previews/remote hosts keep working.
const backendUrl = process.env.VITE_BACKEND_URL ?? "http://127.0.0.1:8000";
const mockUrl = process.env.VITE_MOCK_URL ?? "http://127.0.0.1:8001";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "0.0.0.0",
    port: 5173,
    allowedHosts: true,
    proxy: {
      "/api": { target: backendUrl, changeOrigin: true },
      "/mock-careers": {
        target: mockUrl,
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/mock-careers/, ""),
      },
    },
  },
  preview: {
    host: "0.0.0.0",
    port: 5173,
    allowedHosts: true,
  },
});
