import { defineConfig, devices } from "@playwright/test";

const PUERTO = 8123;
// Python con las dependencias del backend; en local puede ser el de un entorno virtual
const PYTHON = process.env.PYTHON ?? "python";

export default defineConfig({
  testDir: "e2e",
  forbidOnly: !!process.env.CI,
  reporter: "list",
  use: { baseURL: `http://localhost:${PUERTO}`, locale: "es-MX", trace: "retain-on-failure" },
  projects: [
    { name: "celular", use: { ...devices["Pixel 7"], viewport: { width: 375, height: 812 } } },
    { name: "computadora", use: { ...devices["Desktop Chrome"] } },
  ],
  webServer: {
    command: `DATABASE_URL=sqlite:///$(mktemp -d)/e2e.db exec ${PYTHON} -m uvicorn --factory app.main:create_app --port ${PUERTO} --log-level warning`,
    cwd: "../backend",
    url: `http://localhost:${PUERTO}/api/salud`,
    env: { PEY_MODE: "mock", NEGOCIO_TOKEN: "clave-de-prueba", CODIGO_JURADO: "prueba" },
  },
});
