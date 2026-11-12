import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The Django API runs on :8010; /api calls are passed through so the browser sees one origin.
export default defineConfig({
  plugins: [react()],
  server: { port: 5174, proxy: { "/api": "http://127.0.0.1:8010" } },
});
