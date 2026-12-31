import { act, render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import App from "./App";
import { CONFIG, pedido, servidor } from "./pruebas";

test("si el servidor está dormido lo dice y reintenta solo", async () => {
  vi.useFakeTimers();
  window.location.hash = "#/p/tok";
  let intentos = 0;
  servidor({
    "GET /api/config": () => (++intentos <= 2 ? [502, {}] : [200, CONFIG]),
    "GET /api/p/tok": [200, pedido(null)],
  });
  render(<App />);
  await act(() => vi.advanceTimersByTimeAsync(0));
  screen.getByText(/Despertando el servidor/);
  screen.getByRole("button", { name: "Reintentar ahora" });
  await act(() => vi.advanceTimersByTimeAsync(10_000));
  expect(intentos).toBe(3);
  screen.getByText("Mesa de nogal");
});

test("el aviso de privacidad muestra el contacto configurado", async () => {
  window.location.hash = "#/privacidad";
  servidor({ "GET /api/config": [200, { ...CONFIG, contacto_privacidad: "datos@example.com" }] });
  render(<App />);
  expect((await screen.findByRole("link", { name: "datos@example.com" })).getAttribute("href")).toBe("mailto:datos@example.com");
});
