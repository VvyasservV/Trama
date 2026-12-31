import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, test, vi } from "vitest";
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

const METRICAS = {
  pedidos: 2, pedidos_demo: 0, liquidados: 0, vendido_mxn: "2000.00", cobrado_mxn: "500.00", por_cobrar_mxn: "1500.00",
  recibido_codi_mxn: "500.00", cobros: { generados: 1, pagados: 1, expirados: 0, qr: 1, push: 0 },
  conversion_cobro_a_pago: 1, mediana_seg_qr_a_pago: 38, mediana_seg_etapa_a_pago: 240,
  comision_tarjeta_evitada_est_mxn: "20.00", supuesto_tarjeta: "3.5%", pagos_por_hora: Array(24).fill(0), pagos_por_dia: [],
  devoluciones_pendientes: 0, toca_pagar_mxn: "500.00", pendientes_total: 2, pendientes: [
    { id: 5, folio: "TR-005", cliente: "Eva Luna", etapa: "Anticipo", monto: "500.00", toca: "pagar", desde: new Date(Date.now() - 3 * 864e5).toISOString() },
    { id: 4, folio: "TR-004", cliente: "Luz Paz", etapa: "Liquidación", monto: "1000.00", toca: "avisar", desde: null },
  ],
};
const conMetricas = (cambios = {}, cuenta = {}): Record<string, [number, unknown]> => ({
  ...BASE, "GET /api/negocio/cuenta": [200, { ...CUENTA, ...cuenta }], "GET /api/negocio/metricas": [200, { ...METRICAS, ...cambios }],
});

test("el Resumen empieza por quién debe y qué hacer", async () => {
  servidor(conMetricas());
  abrir("");
  await screen.findByText("$500.00 por pagar ahora");
  const recordar = screen.getByRole("link", { name: "Recordarle a Eva Luna" });
  expect(recordar.getAttribute("href")).toBe("#/negocio/pedidos/5");
  expect(recordar.closest("li")!.textContent).toMatch(/Anticipo.*hace 3 días.*\$500\.00/);
  expect(screen.getByRole("link", { name: "Pedirle el pago a Luz Paz" }).getAttribute("href")).toBe("#/negocio/pedidos/4");
  expect(document.body.textContent).not.toMatch(/mediana/);
});

test("sin pendientes lo dice, y sin pedidos invita a crear el primero", async () => {
  servidor(conMetricas({ pendientes: [], pendientes_total: 0, toca_pagar_mxn: "0.00" }));
  abrir("");
  await screen.findByText(/Nadie te debe/);
  cleanup();
  servidor(conMetricas({ pendientes: [], pendientes_total: 0, toca_pagar_mxn: "0.00", pedidos: 0 }));
  abrir("");
  await screen.findByRole("link", { name: "Crear mi primer pedido" });
});

test("el menú tiene lo de diario y «Salir» está en Cuenta", async () => {
  const s = servidor({ ...conMetricas(), "GET /api/negocio/actividad": [200, []], "POST /api/negocio/salir": [200, {}] });
  abrir("");
  const menu = await screen.findByRole("navigation", { name: "Panel" });
  expect(within(menu).getAllByRole("link").map((a) => a.textContent)).toEqual(["Resumen", "Pedidos", "Pagos", "Diseño", "Cuenta"]);
  expect(screen.queryByRole("button", { name: "Cerrar sesión" })).toBeNull();
  fireEvent.click(within(menu).getByRole("link", { name: "Cuenta" }));
  fireEvent.click(await screen.findByRole("button", { name: "Cerrar sesión" }));
  await screen.findByRole("heading", { name: "Entra a tu panel" });
  expect(s.pedidas).toContain("POST /api/negocio/salir");
});

test("un pedido nuevo pide tres datos y las etapas se personalizan aparte", async () => {
  let enviado: { etapas: unknown[] } | null = null;
  servidor({
    ...BASE, "GET /api/negocio/pedidos/9": [200, pedido(null, { id: 9 })],
    "POST /api/negocio/pedidos": ((o: RequestInit) => { enviado = JSON.parse(o.body as string); return [200, pedido(null, { id: 9 })]; }) as never,
  });
  abrir("/nuevo");
  fireEvent.change(await screen.findByLabelText("Total (MXN)"), { target: { value: "1000" } });
  expect(screen.getAllByRole("textbox")).toHaveLength(3);
  expect(screen.getByRole("button", { name: "30 / 40 / 30" }).getAttribute("aria-pressed")).toBe("true");
  expect(screen.getByRole("list", { name: "Etapas de pago" }).textContent).toMatch(/Anticipo.*\$300\.00.*Avance.*\$400\.00.*Liquidación.*\$300\.00/);
  fireEvent.click(screen.getByRole("button", { name: "50 / 50" }));
  fireEvent.click(screen.getByRole("button", { name: "Personalizar etapas" }));
  fireEvent.change(screen.getAllByLabelText("Nombre de la etapa")[0], { target: { value: "Apartado" } });
  expect(screen.getByRole("button", { name: "50 / 50" }).getAttribute("aria-pressed")).toBe("false");
  fireEvent.submit(screen.getByLabelText("Cliente").closest("form")!);
  await waitFor(() => expect(enviado).not.toBeNull());
  expect(enviado!.etapas).toEqual([
    { nombre: "Apartado", al_pagar: "En proceso", monto: "500.00" }, { nombre: "Liquidación", al_pagar: "Entregado", monto: "500.00" },
  ]);
});

test("en un pedido solo destaca el siguiente paso", async () => {
  const principal = () => [...document.querySelectorAll(".boton-principal")].map((b) => b.textContent);
  const s = servidor({ ...BASE, "GET /api/negocio/pedidos/5": [200, pedido(null, { id: 5 })] });
  abrir("/pedidos/5");
  await screen.findByText(/Mándale el enlace a Ana para que pague “Anticipo”/);
  expect(principal()).toEqual(["Mandar por WhatsApp"]);
  cleanup();
  s.rutas["GET /api/negocio/pedidos/5"] = [200, pedido(null, { id: 5, etapas: [{ ...pedido(null).etapas[0], estado: "pendiente" }] })];
  abrir("/pedidos/5");
  await screen.findByRole("button", { name: /Solicitar pago/ });
  expect(principal()).toHaveLength(1);
  cleanup();
  s.rutas["GET /api/negocio/pedidos/5"] = [200, pedido(null, { id: 5, puede_cobrar: false })];
  abrir("/pedidos/5");
  await screen.findByRole("link", { name: "Conectar pey" });
  expect(principal()).toEqual(["Conectar pey"]);
});

describe("negocio nuevo", () => {
  const NUEVO = { webhook_listo: false, llave_lista: false };
  const VACIO = { pedidos: 0, pendientes: [], pendientes_total: 0, toca_pagar_mxn: "0.00" };
  test("se registra sin llave de pey y llega a sus primeros pasos", async () => {
    sessionStorage.clear();
    const s = servidor({ ...conMetricas(VACIO, NUEVO), "POST /api/negocios/registro": [200, { token: "s3", nombre: "Flores Lupita" }] });
    abrir("/registro");
    fireEvent.change(await screen.findByLabelText("Nombre del negocio"), { target: { value: "Flores Lupita" } });
    expect(screen.queryByLabelText(/API key/)).toBeNull();
    await entrar();
    await screen.findByRole("heading", { name: "Primeros pasos" });
    expect(window.location.hash).toBe("#/negocio/metricas");
    expect(s.pedidas).toContain("POST /api/negocios/registro");
  });
  test("los pasos se marcan y desaparecen al terminar", async () => {
    servidor(conMetricas(VACIO, NUEVO));
    abrir("");
    const lista = await screen.findByRole("list", { name: "Primeros pasos" });
    const pasos = () => within(screen.getByRole("list", { name: "Primeros pasos" })).getAllByRole("listitem").map((li) => li.dataset.estado);
    expect(pasos()).toEqual(["sigue", "falta", "falta"]);
    expect(within(lista).getByRole("link", { name: "Crear mi primer pedido" }).getAttribute("href")).toBe("#/negocio/nuevo");
    cleanup();
    servidor(conMetricas({}, NUEVO));
    abrir("");
    await screen.findByRole("list", { name: "Primeros pasos" });
    expect(pasos()).toEqual(["hecho", "sigue", "falta"]);
    cleanup();
    servidor(conMetricas());
    abrir("");
    await screen.findByText("$500.00 por pagar ahora");
    expect(screen.queryByRole("list", { name: "Primeros pasos" })).toBeNull();
  });
  test("primero pide la llave y después los avisos", async () => {
    servidor({ ...conMetricas(VACIO, NUEVO), "GET /api/negocio/actividad": [200, []] });
    abrir("/cuenta");
    await screen.findByRole("heading", { name: "Conecta tu cuenta de pey" });
    expect(screen.queryByRole("heading", { name: "Activa los avisos de pago" })).toBeNull();
  });
});

test("con pocos pedidos no aparece «Ver más»", async () => {
  servidor({ ...BASE, "GET /api/negocio/pedidos": [200, [RESUMEN]] });
  abrir("/pedidos");
  await screen.findByText("TR-005");
  expect(screen.queryByRole("button", { name: "Ver más" })).toBeNull();
});
