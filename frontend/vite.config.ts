import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

// En desarrollo, /api se manda al backend de FastAPI (puerto 8000)
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: { "/api": "http://localhost:8000" },
  },
  test: {
    environment: "jsdom",
    include: ["src/**/*.test.tsx"],
    setupFiles: ["src/pruebas.ts"],
    restoreMocks: true,
  },
});
