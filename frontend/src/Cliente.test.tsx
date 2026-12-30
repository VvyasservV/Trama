import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, test, vi } from "vitest";
import Cliente from "./Cliente";
import { CONFIG, ocultar, pedido, servidor, usarTactil } from "./pruebas";

const PEDIDO = "GET /api/p/tok";
const ESTADO = "GET /api/p/tok/estado";
const avanzar = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));
const abrir = async () => {
  vi.useFakeTimers();
  render(<Cliente token="tok" config={CONFIG} />);
  await avanzar(0);
};

describe("forma de pago", () => {
  test("en el celular propone el cobro al celular", async () => {
    usarTactil(true);
    servidor({ [PEDIDO]: [200, pedido(null)] });
    await abrir();
    expect((screen.getByRole("radio", { name: "Cobro a mi celular" }) as HTMLInputElement).checked).toBe(true);
    screen.getByRole("radio", { name: "Pagar desde otro dispositivo" });
  });
  test("en la computadora propone el QR", async () => {
    servidor({ [PEDIDO]: [200, pedido(null)] });
    await abrir();
    expect((screen.getByRole("radio", { name: "Escanear QR" }) as HTMLInputElement).checked).toBe(true);
  });
  test("solo el celular ofrece guardar la imagen del QR", async () => {
    servidor({ [PEDIDO]: [200, pedido({ qr_image: "aGk=" })] });
    await abrir();
    expect(screen.queryByText("Guardar imagen del QR")).toBeNull();
    cleanup();
    usarTactil(true);
    await abrir();
    expect(screen.getByText("Guardar imagen del QR").getAttribute("href")).toBe("data:image/png;base64,aGk=");
  });
});

describe("mientras espera el pago", () => {
  test("pregunta por la versión corta y solo pide el pedido si cambió", async () => {
    const s = servidor({ [PEDIDO]: [200, pedido({})], [ESTADO]: [200, { version: "v1" }] });
    await abrir();
    await avanzar(9_000);
    expect(s.pedidas).toEqual([PEDIDO, ESTADO, ESTADO, ESTADO]);
    s.rutas[ESTADO] = [200, { version: "v2" }];
    s.rutas[PEDIDO] = [200, pedido(null, { version: "v2", cobrado: "1000.00", etapas: [{ ...pedido(null).etapas[0], pagado: "1000.00", restante: "0.00", estado: "pagada" }] })];
    await avanzar(3_000);
    expect(s.pedidas.filter((r) => r === PEDIDO)).toHaveLength(2);
    screen.getByText(/¡Pago recibido por \$1,000.00!/);
  });
  test("después del primer minuto pregunta cada 10 segundos", async () => {
    const s = servidor({ [PEDIDO]: [200, pedido({})], [ESTADO]: [200, { version: "v1" }] });
    await abrir();
    await avanzar(60_000);
    const antes = s.pedidas.length;
    await avanzar(30_000);
    expect(s.pedidas.length - antes).toBeLessThanOrEqual(4);
    expect(s.pedidas.length - antes).toBeGreaterThanOrEqual(3);
  });
  test("con la pestaña oculta no pregunta, y al volver pregunta enseguida", async () => {
    const s = servidor({ [PEDIDO]: [200, pedido({})], [ESTADO]: [200, { version: "v1" }] });
    await abrir();
    ocultar(true);
    await avanzar(120_000);
    expect(s.pedidas).toEqual([PEDIDO]);
    ocultar(false);
    await avanzar(0);
    expect(s.pedidas).toEqual([PEDIDO, ESTADO]);
  });
  test("si se cae la red lo dice y conserva el QR", async () => {
    const s = servidor({ [PEDIDO]: [200, pedido({})], [ESTADO]: "sin red" });
    await abrir();
    await avanzar(3_000);
    screen.getByText(/Sin conexión/);
    screen.getByTitle("Código QR CoDi para pagar");
    s.rutas[ESTADO] = [200, { version: "v1" }];
    await avanzar(3_000);
    expect(screen.queryByText(/Sin conexión/)).toBeNull();
  });
  test("el lector de pantalla solo oye que está listo, que queda un minuto y que venció", async () => {
    const s = servidor({ [PEDIDO]: [200, pedido({})], [ESTADO]: [200, { version: "v1" }] });
    await abrir();
    const vivas = () => [...document.querySelectorAll("[aria-live], [role=status]")].map((n) => n.textContent).join("|");
    const listo = vivas();
    expect(listo).toMatch(/listo/i);
    await avanzar(10_000);
    expect(vivas()).toBe(listo);
    await avanzar(531_000);
    const minuto = vivas();
    expect(minuto).toMatch(/un minuto/);
    await avanzar(10_000);
    expect(vivas()).toBe(minuto);
    s.rutas[PEDIDO] = [200, pedido({ estado: "expirado" }, { version: "v2" })];
    await avanzar(50_000);
    expect(vivas()).toMatch(/venció/);
  });
  test("«Ya pagué» consulta al banco y avisa si todavía no se ve", async () => {
    const s = servidor({
      [PEDIDO]: [200, pedido({})], [ESTADO]: [200, { version: "v1" }],
      "POST /api/p/tok/etapas/1/comprobar": [200, pedido({})],
    });
    await abrir();
    fireEvent.click(screen.getByRole("button", { name: "Ya pagué" }));
    await avanzar(0);
    expect(s.pedidas).toContain("POST /api/p/tok/etapas/1/comprobar");
    screen.getByText(/Todavía no vemos tu pago/);
  });
});

test("un enlace que no existe no ofrece reintentar; un error del servidor sí", async () => {
  const s = servidor({ [PEDIDO]: [404, { detail: "No encontramos ese pedido" }] });
  await abrir();
  screen.getByText("No encontramos ese pedido");
  expect(screen.queryByRole("button", { name: "Reintentar" })).toBeNull();
  s.rutas[PEDIDO] = [500, {}];
  cleanup();
  render(<Cliente token="tok" config={CONFIG} />);
  await avanzar(0);
  s.rutas[PEDIDO] = [200, pedido(null)];
  fireEvent.click(screen.getByRole("button", { name: "Reintentar" }));
  await avanzar(0);
  screen.getByText("Mesa de nogal");
});

test("el botón de la demo muestra su error", async () => {
  servidor({
    [PEDIDO]: [200, pedido(null, { demo: true, precio_demo: "1.00", etapas: [{ ...pedido(null).etapas[0], estado: "pendiente" }] })],
    "POST /api/p/tok/demo/avanzar": [500, { detail: "No se pudo avisar" }],
  });
  await abrir();
  fireEvent.click(screen.getByRole("button", { name: /ya se puede pagar/ }));
  await avanzar(0);
  screen.getByText("No se pudo avisar");
});
