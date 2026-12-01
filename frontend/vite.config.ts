import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
export default defineConfig({
  plugins: [react()],
  server: {
    host: "0.0.0.0",
    port: 3000,
    allowedHosts: [
      "c0c378dc662c8191bac99f4592e96c75--3000--preview.chatgpt.site",
    ],
    proxy: {
      "/api": { target: "http://127.0.0.1:3001", changeOrigin: false },
      "/health": { target: "http://127.0.0.1:3001", changeOrigin: false },
    },
  },
  build: { sourcemap: false },
});
