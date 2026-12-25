import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  // While developing, the page runs on 5180 and passes API calls to the backend.
  server: { port: 5180, proxy: { "/api": "http://127.0.0.1:8010" } },
});
