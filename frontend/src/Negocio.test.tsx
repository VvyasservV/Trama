import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import App from "./App";
import { CONFIG, ocultar, pedido, servidor } from "./pruebas";

const CUENTA = {
  nombre: "Flores Lupita", principal: false, giro: "", correo: "lupita@ejemplo.mx", rfc: "", webhook_ruta: "/w/1", webhook_listo: true, llave_lista: true,
};
const RESUMEN = { id: 5, folio: "TR-005", cliente: "Eva", descripcion: "Ramo", total: "500", cobrado: "0", estado: "Nuevo", liquidado: false, demo: false, creado: "2026-12-30T10:00:00Z", con_factura: false };
const BASE: Record<string, [number, unknown]> = { "GET /api/config": [200, CONFIG], "GET /api/negocio/cuenta": [200, CUENTA] };
const entrar = async () => {
  fireEvent.change(await screen.findByLabelText("Correo"), { target: { value: "lupita@ejemplo.mx" } });
  fireEvent.change(screen.getByLabelText("Contraseña"), { target: { value: "flores-2026" } });
  fireEvent.submit(screen.getByLabelText("Contraseña").closest("form")!);
};
const abrir = (vista: string) => {
  window.location.hash = `#/negocio${vista}`;
  render(<App />);
};
beforeEach(() => sessionStorage.setItem("trama_negocio", "s1"));

test("al vencer la sesión pide entrar y regresa a la misma vista sin perder lo escrito", async () => {
  const s = servidor({
    ...BASE, "POST /api/negocio/pedidos": [401, { detail: "Sesión inválida" }],
    "POST /api/negocios/entrar": [200, { token: "s2", nombre: "Flores Lupita" }],
  });
  abrir("/nuevo");
  fireEvent.change(await screen.findByLabelText("Cliente"), { target: { value: "Eva Luna" } });
  fireEvent.change(screen.getByLabelText("Total (MXN)"), { target: { value: "500" } });
  fireEvent.submit(screen.getByLabelText("Cliente").closest("form")!);
  await screen.findByText(/Tu sesión venció/);
  await entrar();
  await waitFor(() => expect(screen.queryByText(/Tu sesión venció/)).toBeNull());
  expect((screen.getByLabelText("Cliente") as HTMLInputElement).value).toBe("Eva Luna");
  expect(sessionStorage.getItem("trama_negocio")).toBe("s2");
  expect(s.pedidas).toContain("POST /api/negocios/entrar");
});

test("una carga con la sesión vencida lleva al acceso", async () => {
  servidor({ ...BASE, "GET /api/negocio/pedidos": [401, {}] });
  abrir("/pedidos");
  await screen.findByText(/Tu sesión venció/);
});

test.each([
  ["/pedidos", ["pedidos"]], ["/pagos", ["pagos", "pagos-sin-asignar"]], ["/pedidos/5", ["pedidos/5"]], ["", ["metricas"]],
])("si falla la carga de «%s» ofrece reintentar", async (vista, rutas) => {
  const s = servidor({ ...BASE, ...Object.fromEntries(rutas.map((r) => [`GET /api/negocio/${r}`, [500, {}] as [number, unknown]])) });
  abrir(vista);
  const boton = (await screen.findAllByRole("button", { name: "Reintentar" }))[0];
  const antes = s.pedidas.length;
  fireEvent.click(boton);
  await waitFor(() => expect(s.pedidas.length).toBeGreaterThan(antes));
});

test("Pagos distingue «no hay» de «no se pudo cargar»", async () => {
  servidor({ ...BASE, "GET /api/negocio/pagos": [200, []], "GET /api/negocio/pagos-sin-asignar": [200, []] });
  abrir("/pagos");
  await screen.findByText(/Todavía no hay pagos/);
});

test("el folio es un enlace al pedido", async () => {
  servidor({ ...BASE, "GET /api/negocio/pedidos": [200, [RESUMEN]], "GET /api/negocio/pedidos/5": [200, pedido(null, { id: 5, folio: "TR-005" })] });
  abrir("/pedidos");
  const enlace = await screen.findByRole("link", { name: "TR-005" });
  expect(enlace.getAttribute("href")).toBe("#/negocio/pedidos/5");
  expect(within(enlace.closest("tr")!).queryAllByRole("button")).toHaveLength(0);
});

test("solo dice «Enlace copiado» si se copió", async () => {
  servidor({ ...BASE, "GET /api/negocio/pedidos/5": [200, pedido(null, { id: 5 })] });
  const writeText = vi.fn().mockRejectedValueOnce(new Error("sin permiso")).mockResolvedValueOnce(undefined);
  vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
  abrir("/pedidos/5");
  const boton = await screen.findByRole("button", { name: "Copiar enlace" });
  fireEvent.click(boton);
  await screen.findByText(/No se pudo copiar/);
  expect(screen.queryByText("Enlace copiado")).toBeNull();
  fireEvent.click(boton);
  await screen.findByText("Enlace copiado");
});

test("no vuelve a consultar un pedido liquidado ni con la pestaña oculta", async () => {
  vi.useFakeTimers();
  const RUTA = "GET /api/negocio/pedidos/5";
  const s = servidor({ ...BASE, [RUTA]: [200, pedido({}, { id: 5 })] });
  abrir("/pedidos/5");
  for (let i = 0; i < 4; i++) await act(() => vi.advanceTimersByTimeAsync(0)); // configuración, cuenta y pedido
  await act(() => vi.advanceTimersByTimeAsync(11_000));
  const veces = () => s.pedidas.filter((r) => r === RUTA).length;
  expect(veces()).toBeGreaterThan(1);
  ocultar(true);
  const antes = veces();
  await act(() => vi.advanceTimersByTimeAsync(60_000));
  expect(veces()).toBe(antes);
  s.rutas[RUTA] = [200, pedido(null, { id: 5, liquidado: true })];
  ocultar(false);
  await act(() => vi.advanceTimersByTimeAsync(0));
  const fin = veces();
  await act(() => vi.advanceTimersByTimeAsync(120_000));
  expect(veces()).toBe(fin);
});

test("la lista de pedidos se pide por partes con «Ver más»", async () => {
  const fila = (id: number) => ({ ...RESUMEN, id, folio: `TR-${id}` });
  const primera = Array.from({ length: 50 }, (_, i) => fila(60 - i));
  const s = servidor({
    ...BASE, "GET /api/negocio/pedidos": [200, primera], "GET /api/negocio/pedidos?antes_de=11": [200, [fila(10), fila(9)]],
  });
  abrir("/pedidos");
  fireEvent.click(await screen.findByRole("button", { name: "Ver más" }));
  await screen.findByText("TR-9");
  expect(screen.getByText("TR-60")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Ver más" })).toBeNull();
  expect(s.pedidas.filter((r) => r.includes("antes_de"))).toHaveLength(1);
});

test("con pocos pedidos no aparece «Ver más»", async () => {
  servidor({ ...BASE, "GET /api/negocio/pedidos": [200, [RESUMEN]] });
  abrir("/pedidos");
  await screen.findByText("TR-005");
  expect(screen.queryByRole("button", { name: "Ver más" })).toBeNull();
});
