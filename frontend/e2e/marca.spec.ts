import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import LISTOS from "../src/marca/estilos.json" with { type: "json" };
import { cabe, sinErroresDeAccesibilidad } from "./ayudas";

// Su propio negocio: el diseño del principal lo usan los demás recorridos
test.describe.configure({ mode: "serial" });
let auth: { Authorization: string };
let enlace: string;

test.beforeAll(async ({ playwright }, info) => {
  const r = await playwright.request.newContext({ baseURL: info.project.use.baseURL });
  const cuenta = { nombre: "Taller Nogal", giro: "Muebles", correo: `nogal-${info.project.name}-${Date.now()}@ejemplo.mx`, clave: "nogal-2026" };
  auth = { Authorization: `Bearer ${(await (await r.post("/api/negocios/registro", { data: cuenta })).json()).token}` };
  const p = await r.post("/api/negocio/pedidos", {
    headers: auth,
    data: { cliente: "Ana Ruiz", descripcion: "Mesa de nogal", total: "1000", etapas: [{ nombre: "Anticipo", monto: "500", al_pagar: "En producción" }, { nombre: "Liquidación", monto: "500" }] },
  });
  enlace = `/#/p/${(await p.json()).token}`;
  await r.dispose();
});

async function vestir(request: APIRequestContext, marca: object) {
  const r = await request.put("/api/negocio/marca", { headers: auth, data: marca });
  expect(r.status(), await r.text()).toBe(200);
}
async function abrir(page: Page) {
  await page.goto("about:blank"); // cambiar solo lo que va después de # no recarga la página
  await page.goto(enlace);
  await expect(page.locator(".marca-encabezado")).toBeVisible();
}
const tamano = (page: Page, selector: string) => page.locator(selector).evaluate((e) => {
  const { width, height } = e.getBoundingClientRect();
  return Math.min(width, height * 20);
});

for (const [parte, estilos] of [["primera mitad", LISTOS.slice(0, 7)], ["segunda mitad", LISTOS.slice(7)]] as const) {
  test(`los estilos listos se leen y caben: ${parte}`, async ({ page, request, isMobile }) => {
    test.skip(!isMobile, "quien paga casi siempre usa el celular");
    test.setTimeout(60_000);
    for (const { nombre, marca } of estilos) {
      await test.step(nombre, async () => {
        await vestir(request, marca);
        await abrir(page);
        await cabe(page);
        await sinErroresDeAccesibilidad(page);
      });
    }
  });
}

test("ningún diseño toca el QR ni el verde del pago", async ({ page, request, isMobile }) => {
  await vestir(request, {
    ...LISTOS.find((l) => l.nombre === "Joyería")!.marca, estilo: { qr_marco: "sello", tarjeta: "cristal" },
    marca_agua: { tipo: "texto", texto: "Taller Nogal", opacidad: 25 }, animaciones: { fondo: "burbujas", festejo: "confeti" },
  });
  await abrir(page);
  if (isMobile) await page.getByText("Pagar desde otro dispositivo").click();
  await page.getByRole("button", { name: /^Pagar/ }).click();
  const qr = page.getByRole("img", { name: "Código QR CoDi para pagar" });
  await expect(qr).toBeVisible();
  await qr.scrollIntoViewIfNeeded();
  await page.waitForTimeout(400); // la animación de entrada del QR
  const visto = await qr.evaluate((e) => {
    const c = e.getBoundingClientRect();
    const filtros: string[] = [];
    for (let n: Element | null = e; n; n = n.parentElement) filtros.push(getComputedStyle(n).filter.replace("blur(0px)", "none"), getComputedStyle(n).opacity);
    const encima = [[0.1, 0.1], [0.5, 0.5], [0.9, 0.9]].map(([x, y]) => document.elementsFromPoint(c.x + c.width * x, c.y + c.height * y)[0]);
    return { filtros: [...new Set(filtros)].sort(), libre: encima.every((n) => e.contains(n)), fondo: getComputedStyle(e.parentElement!).backgroundColor };
  });
  expect(visto).toEqual({ filtros: ["1", "none"], libre: true, fondo: "rgb(255, 255, 255)" });
  await sinErroresDeAccesibilidad(page);
  await page.getByRole("button", { name: /Simular pago/ }).click();
  await expect(page.getByText("¡Pago recibido por $500.00!")).toBeVisible();
  await expect(page.locator(".festejo")).toBeAttached();
  // El color cambia con una transición: se espera a que termine
  await expect.poll(() => page.locator(".pagada .etapa-marca").first().evaluate((e) => {
    const [r, g, b] = getComputedStyle(e).backgroundColor.match(/[\d.]+/g)!.map(Number);
    return g > Math.max(r, b) ? "verde" : getComputedStyle(e).backgroundColor;
  })).toBe("verde");
  await sinErroresDeAccesibilidad(page);
});

test("el fondo llena la pantalla, no solo la columna", async ({ page, request }) => {
  await vestir(request, { fondo: { patron: "puntos" }, marca_agua: { tipo: "texto", texto: "Taller Nogal", acomodo: "centro" }, animaciones: { entrada: "deslizar" } });
  await abrir(page);
  const fondo = await page.locator(".fondo-marca").boundingBox();
  const pantalla = await page.evaluate(() => ({ width: document.documentElement.clientWidth, height: innerHeight }));
  expect(fondo).toMatchObject({ x: 0, y: 0, ...pantalla });
  // Una sola marca de agua tiene que asomar entre los recuadros
  expect((await page.locator(".agua i").boundingBox())!.width).toBeGreaterThan(200);
});

test("con movimiento reducido no hay bienvenida, festejo ni fondo animado", async ({ page, request, isMobile }) => {
  test.skip(isMobile, "basta con revisarlo una vez");
  await page.emulateMedia({ reducedMotion: "reduce" });
  await vestir(request, { estilo: { bienvenida: "cortina" }, animaciones: { fondo: "burbujas", boton: "pulso", entrada: "rebote" } });
  await abrir(page);
  await expect(page.locator(".fondo-particulas")).toBeHidden();
  await expect(page.locator(".bienvenida")).toBeHidden();
  expect(await page.locator(".cliente > *").evaluateAll((l) => l.filter((e) => /^m-/.test(getComputedStyle(e).animationName)).length)).toBe(0);
});

test("el dueño diseña su página, sube su logo y su cliente la ve", async ({ page, request }) => {
  const errores: string[] = [];
  page.on("pageerror", (e) => errores.push(e.message));
  await page.goto("/");
  await page.evaluate((t) => sessionStorage.setItem("trama_negocio", t), auth.Authorization.slice(7));
  await page.goto("/#/negocio/marca");
  const seccion = (name: string) => page.getByRole("navigation", { name: "Qué quieres cambiar" }).getByRole("button", { name });
  const previa = page.frameLocator('iframe[title^="Vista previa"]');
  await page.getByRole("button", { name: "Taller de madera" }).click();
  await expect(previa.getByText("Taller Nogal").first()).toBeVisible();
  await expect.poll(() => previa.locator("html").evaluate((e) => getComputedStyle(e).getPropertyValue("--acento").trim())).toBe("rgb(138, 75, 31)");

  // Cada dibujo de la espera tiene que verse: el compilador de CSS ya nos encogió uno a cero
  await seccion("Carga y bienvenida").click();
  for (const carga of ["Círculo", "Puntos que saltan", "Barra", "Telar"]) {
    await page.getByRole("group", { name: "Mientras carga" }).getByRole("button", { name: carga }).click();
    await expect.poll(() => previa.locator(".espera-dibujo").evaluate((e) => e.getBoundingClientRect().width)).toBeGreaterThan(35);
  }
  await page.getByRole("button", { name: "QR", exact: true }).click();
  await expect(previa.getByRole("img", { name: "Código QR CoDi para pagar" })).toBeVisible();

  await seccion("Logo y foto").click();
  const png = await page.evaluate(() => {
    const l = Object.assign(document.createElement("canvas"), { width: 200, height: 200 });
    const c = l.getContext("2d")!;
    c.fillStyle = "#1F4FA3";
    c.fillRect(20, 20, 160, 160);
    return l.toDataURL("image/png").split(",")[1];
  });
  await page.getByLabel("Subir logo").setInputFiles({ name: "logo.png", mimeType: "image/png", buffer: Buffer.from(png, "base64") });
  await expect(previa.locator(".marca-logo")).toBeVisible();
  await page.getByRole("button", { name: "Versión clara" }).click();
  await expect.poll(() => previa.locator("html").evaluate((e) => getComputedStyle(e).getPropertyValue("--acento").trim())).toMatch(/^rgb\(3[0-2], (78|79|80), 16[2-4]\)$/);
  await cabe(page);
  await sinErroresDeAccesibilidad(page);

  await page.getByRole("button", { name: "Guardar diseño" }).click();
  await expect(page.getByText("tus clientes ya ven tu diseño")).toBeVisible();
  await abrir(page);
  await expect(page.locator(".marca-logo")).toBeVisible();
  expect(await tamano(page, ".marca-logo")).toBeGreaterThan(30);
  expect(errores).toEqual([]);

  await request.delete("/api/negocio/marca", { headers: auth });
  await page.goto("about:blank");
  await page.goto(enlace);
  await expect(page.getByRole("heading", { name: "Mesa de nogal" })).toBeVisible();
  await expect(page.locator(".marca-encabezado")).toHaveCount(0);
});
