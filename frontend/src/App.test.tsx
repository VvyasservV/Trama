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
