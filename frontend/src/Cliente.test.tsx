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

describe("mientras se genera el cobro", () => {
  const COBRAR = "POST /api/p/tok/etapas/1/cobro";
  /** El servidor no contesta hasta que la prueba lo diga. */
  const cobroLento = async () => {
    let contestar!: (r: Response) => void;
    const lenta = new Promise<Response>((r) => { contestar = r; });
    servidor({ [PEDIDO]: [200, pedido(null)], [ESTADO]: [200, { version: "v1" }] });
    const normal = window.fetch;
    vi.stubGlobal("fetch", (ruta: string, o: RequestInit = {}) => (`${o.method ?? "GET"} ${ruta}` === COBRAR ? lenta : normal(ruta, o)));
    await abrir();
    return (estado: number, cuerpo: unknown) => act(async () => {
      contestar(new Response(JSON.stringify(cuerpo), { status: estado, headers: { "Content-Type": "application/json" } }));
      await vi.advanceTimersByTimeAsync(0);
    });
  };
  const espera = () => screen.queryByText("Generando tu código QR…");

  test("la silueta ocupa el lugar del QR hasta que llega", async () => {
    const contestar = await cobroLento();
    fireEvent.click(screen.getByRole("button", { name: /^Pagar/ }));
    expect(espera()).not.toBeNull();
    const marco = document.querySelector(".qr")!;
    expect(marco.querySelector(".hueso")).not.toBeNull();
    expect(screen.queryByRole("button", { name: /Pagar|Generando/ })).toBeNull();
    await contestar(200, pedido({}));
    screen.getByTitle("Código QR CoDi para pagar");
    expect(document.querySelector(".qr")).toBe(marco); // el mismo recuadro: la página no brinca
    expect(document.querySelector(".hueso")).toBeNull();
  });
  test("si falla, regresa a las opciones con el motivo", async () => {
    const contestar = await cobroLento();
    fireEvent.click(screen.getByRole("button", { name: /^Pagar/ }));
    await contestar(502, { detail: "pey no respondió" });
    expect(espera()).toBeNull();
    screen.getByText("pey no respondió");
    screen.getByRole("button", { name: /^Pagar/ });
  });
  test("al celular dice que se está mandando, sin recuadro de QR", async () => {
    usarTactil(true);
    await cobroLento();
    fireEvent.change(screen.getByLabelText(/Celular registrado/), { target: { value: "5512345678" } });
    fireEvent.click(screen.getByRole("button", { name: /^Pagar/ }));
    screen.getByText("Mandando el cobro a tu celular…");
    expect(document.querySelector(".hueso")).not.toBeNull();
    expect(document.querySelector(".qr")).toBeNull();
  });
  test("al volver a abrir la página con el cobro a medias también se ve", async () => {
    servidor({ [PEDIDO]: [200, pedido({ estado: "creando", qr_string: null })], [ESTADO]: [200, { version: "v1" }] });
    await abrir();
    expect(espera()).not.toBeNull();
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

describe("lo primero es pagar", () => {
  const antes = (a: Element, b: Element) => expect(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  test("lo que toca pagar va antes que el avance y las etapas", async () => {
    servidor({ [PEDIDO]: [200, pedido(null)] });
    await abrir();
    screen.getByRole("heading", { name: "Te toca pagar: Anticipo" });
    antes(screen.getByRole("button", { name: /^Pagar/ }), screen.getByRole("progressbar"));
    antes(screen.getByRole("progressbar"), document.querySelector(".etapas")!);
  });
  test("al pagar, la confirmación queda donde estaba el cobro", async () => {
    const s = servidor({ [PEDIDO]: [200, pedido({})], [ESTADO]: [200, { version: "v2" }] });
    await abrir();
    s.rutas[PEDIDO] = [200, pedido(null, { version: "v2", cobrado: "1000.00", etapas: [{ ...pedido(null).etapas[0], pagado: "1000.00", restante: "0.00", estado: "pagada" }] })];
    await avanzar(3_000);
    antes(screen.getByText(/¡Pago recibido/), screen.getByRole("progressbar"));
  });
  test("si no toca pagar, dice quién avisa y de qué", async () => {
    servidor({ [PEDIDO]: [200, pedido(null, { etapas: [{ ...pedido(null).etapas[0], estado: "pendiente" }] })] });
    await abrir();
    screen.getByText(/Por ahora no tienes nada que pagar. Taller te avisará cuando toque Anticipo/);
  });
  test("sin los 10 dígitos dice qué falta en vez de dejar el botón apagado", async () => {
    usarTactil(true);
    const s = servidor({ [PEDIDO]: [200, pedido(null)] });
    await abrir();
    fireEvent.click(screen.getByRole("button", { name: /^Pagar/ }));
    screen.getByText("Escribe los 10 dígitos de tu celular.");
    expect(document.activeElement).toBe(screen.getByLabelText(/Celular registrado/));
    expect(s.pedidas).toEqual([PEDIDO]);
  });
});

describe("quien paga por primera vez", () => {
  test("puede ver cómo se paga con CoDi según la forma que eligió", async () => {
    servidor({ [PEDIDO]: [200, pedido(null)] });
    await abrir();
    const ayuda = screen.getByText("¿Primera vez con CoDi?").closest("details")!;
    expect(ayuda.open).toBe(false);
    expect(ayuda.textContent).toMatch(/escanea/i);
    fireEvent.click(screen.getByRole("radio", { name: "Cobro a mi celular" }));
    expect(ayuda.textContent).toMatch(/solicitud/i);
    expect(ayuda.textContent).toContain("$1,000.00");
  });
  test("si el negocio aún no puede cobrar, no le pide pagar", async () => {
    servidor({ [PEDIDO]: [200, pedido(null, { puede_cobrar: false })] });
    await abrir();
    screen.getByText(/Taller todavía no activa sus cobros/);
    expect(screen.queryByRole("button", { name: /^Pagar/ })).toBeNull();
  });
});
