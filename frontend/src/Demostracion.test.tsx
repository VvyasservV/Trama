import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import App from "./App";
import { CONFIG, servidor, usarTactil } from "./pruebas";

const avanzar = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));
const pulsar = async (nombre: string | RegExp) => {
  fireEvent.click(screen.getByRole("button", { name: nombre }));
  await avanzar(2_000);
};
let pedidas: string[];

beforeEach(async () => {
  vi.useFakeTimers();
  // Cualquier otra ruta falla: la demostración no debe hablar con el servidor
  ({ pedidas } = servidor({ "GET /api/config": [200, CONFIG] }));
  window.location.hash = "#/demostracion";
});
const abrir = async () => {
  render(<App />);
  await avanzar(0);
};

test("se recorre completa sin código, sin servidor y sin cobrar", async () => {
  await abrir();
  screen.getByText("Es una demostración: aquí no se cobra dinero.");
  for (const [boton, avisar] of [
    ["Pagar $3,600.00 con CoDi", /Avance de producción.* ya se puede pagar/],
    ["Pagar $4,800.00 con CoDi", /Liquidación.* ya se puede pagar/],
    ["Pagar $3,600.00 con CoDi", null],
  ] as const) {
    await pulsar(boton);
    await pulsar("Simular mi pago");
    if (avisar) await pulsar(avisar);
  }
  screen.getByRole("heading", { name: "Pedido liquidado" });
  expect(screen.getByRole("progressbar").getAttribute("aria-valuenow")).toBe("100");
  await avanzar(60_000);
  expect(pedidas).toEqual(["GET /api/config"]);
});

test("muestra la silueta mientras prepara el cobro y el QR dice que no cobra", async () => {
  await abrir();
  fireEvent.click(screen.getByRole("button", { name: /^Pagar/ }));
  await avanzar(0);
  screen.getByRole("heading", { name: "Preparando tu cobro" });
  await avanzar(2_000);
  screen.getByTitle("Código QR CoDi para pagar");
  screen.getByText("Es una demostración: aquí no se cobra dinero.");
});

test("en el celular no pide un número real", async () => {
  usarTactil(true);
  await abrir();
  expect((screen.getByLabelText(/Celular registrado/) as HTMLInputElement).value).toBe("5500000000");
  await pulsar(/^Pagar/);
  screen.getByText("0000");
});

test("un cobro que vence se puede volver a generar", async () => {
  await abrir();
  await pulsar(/^Pagar/);
  await avanzar(CONFIG.expiracion_seg * 1000 + 2_000);
  screen.getByText("El cobro anterior venció sin pago. Genera uno nuevo.");
  await pulsar(/^Pagar/);
  await pulsar("Simular mi pago");
  screen.getByText("¡Pago recibido por $3,600.00!");
});

test("se puede empezar de nuevo o registrar el negocio", async () => {
  await abrir();
  await pulsar(/^Pagar/);
  await pulsar("Simular mi pago");
  const cierre = within(screen.getByRole("region", { name: "¿Quieres cobrar así?" }));
  expect(cierre.getByRole("link", { name: "Registrar mi negocio" }).getAttribute("href")).toBe("#/negocio/registro");
  await pulsar("Empezar de nuevo");
  screen.getByRole("button", { name: "Pagar $3,600.00 con CoDi" });
  expect(screen.getByRole("progressbar").getAttribute("aria-valuenow")).toBe("0");
});
