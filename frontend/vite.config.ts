import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// En desarrollo, /api se manda al backend de FastAPI (puerto 8000)
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: { "/api": "http://localhost:8000" },
  },
});
