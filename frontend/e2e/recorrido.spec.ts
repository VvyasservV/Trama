import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

async function sinErroresDeAccesibilidad(page: Page) {
  // Las animaciones de entrada dejan el texto a medio aparecer y falsean el contraste
  // Las que están dentro de un <details> cerrado no avanzan hasta que se abre
  await page.evaluate(() => Promise.allSettled(document.getAnimations()
    .filter((a) => a.effect?.getComputedTiming().iterations !== Infinity && (a.effect as KeyframeEffect).target?.checkVisibility()).map((a) => a.finished)).then(() => undefined));
  const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  expect.soft(violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(", ")}`)).toEqual([]);
}

async function cabe(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
}

async function entrar(page: Page) {
  await page.goto("/#/negocio");
  await page.getByLabel("Contraseña").fill("clave-de-prueba");
  await page.getByLabel("Contraseña").press("Enter");
  await expect(page.getByRole("heading", { name: "Resumen" })).toBeVisible();
}

async function crearPedido(page: Page, cliente: string) {
  await page.getByRole("link", { name: "+ Nuevo pedido" }).click();
  await page.getByLabel("Cliente", { exact: true }).fill(cliente);
  await page.getByLabel("Total (MXN)").fill("1000");
  await page.getByLabel("Descripción").fill("Mesa de nogal");
  await page.getByRole("button", { name: "50 / 50" }).click();
  await page.getByRole("button", { name: "Crear pedido" }).click();
  return page.getByLabel("Enlace para el cliente").inputValue();
}

/** Color de fondo ya calculado, como [r, g, b]. */
const fondo = (page: Page, selector: string) => page.locator(selector).first().evaluate((e) =>
  getComputedStyle(e).backgroundColor.match(/[\d.]+/g)!.slice(0, 3).map(Number));

function contraste(a: number[], b: number[]) {
  const luz = (c: number[]) => {
    const [r, g, z] = c.map((v) => (v / 255 <= 0.04045 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4));
    return 0.2126 * r + 0.7152 * g + 0.0722 * z;
  };
  const [clara, oscura] = [luz(a), luz(b)].sort((x, y) => y - x);
  return (clara + 0.05) / (oscura + 0.05);
}

const VERDE_PAGADO = [39, 103, 73];

test("la portada es clara, se lee bien y el botón principal destaca", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  // Un degradado en el fondo impide medir el contraste del texto
  expect(await page.evaluate(() => getComputedStyle(document.body).backgroundImage)).toBe("none");
  expect(contraste(await fondo(page, "body"), [0, 0, 0])).toBeGreaterThan(15);
  expect(contraste(await fondo(page, "body"), await fondo(page, ".hero .boton-principal"))).toBeGreaterThanOrEqual(3);
  await cabe(page);
  await sinErroresDeAccesibilidad(page);
});

test("la portada se lee bien con el chat de ejemplo completo", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" }); // muestra todos los mensajes de una vez
  await page.goto("/");
  await expect(page.getByText("Listo, pagado. ¡Gracias!")).toBeAttached();
  await sinErroresDeAccesibilidad(page);
});

test("la demostración se recorre sin código y sin llamar al servidor", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Ver demostración" }).first().click();
  const llamadas: string[] = [];
  page.on("request", (r) => { if (r.url().includes("/api/")) llamadas.push(r.url()); });
  for (const sigue of [/Avance de producción.* ya se puede pagar/, /Liquidación.* ya se puede pagar/, null]) {
    await page.getByRole("button", { name: /^Pagar/ }).click();
    await page.getByRole("button", { name: "Simular mi pago" }).click();
    if (sigue) await page.getByRole("button", { name: sigue }).click();
  }
  await expect(page.getByRole("heading", { name: "Pedido liquidado" })).toBeVisible();
  await cabe(page);
  await sinErroresDeAccesibilidad(page);
  expect(llamadas).toEqual([]);
});

test("el verde es solo para el dinero confirmado", async ({ page, isMobile }) => {
  await entrar(page);
  await page.goto(await crearPedido(page, "Iris Sol"));
  if (isMobile) await page.getByText("Pagar desde otro dispositivo").click();
  expect(await fondo(page, ".boton-principal")).not.toEqual(VERDE_PAGADO);
  await page.getByRole("button", { name: /^Pagar/ }).click();
  await page.getByRole("button", { name: /Simular pago/ }).click();
  await expect(page.getByText("¡Pago recibido por $500.00!")).toBeVisible();
  await expect.poll(() => fondo(page, ".etapa.pagada .etapa-marca")).toEqual(VERDE_PAGADO);
  expect(await fondo(page, ".barra-progreso div")).toEqual(VERDE_PAGADO);
  await sinErroresDeAccesibilidad(page);
});

test("del pedido al pago y a la siguiente etapa", async ({ page, context, isMobile }) => {
  const errores: string[] = [];
  page.on("pageerror", (e) => errores.push(e.message));
  await entrar(page);
  await sinErroresDeAccesibilidad(page);
  const enlace = await crearPedido(page, "Ana Ruiz");
  await cabe(page);
  await sinErroresDeAccesibilidad(page);

  const cliente = await context.newPage();
  await cliente.goto(enlace);
  if (isMobile) {
    await expect(cliente.getByRole("radio", { name: "Cobro a mi celular" })).toBeChecked();
    await cliente.getByLabel(/Celular registrado/).fill("5512345678");
  } else {
    await expect(cliente.getByRole("radio", { name: "Escanear QR" })).toBeChecked();
  }
  await cabe(cliente);
  await sinErroresDeAccesibilidad(cliente);
  await cliente.getByRole("button", { name: "Pagar $500.00 con CoDi" }).click();
  await expect(cliente.getByText("Esperando tu pago")).toBeVisible();
  await sinErroresDeAccesibilidad(cliente);
  await cliente.getByRole("button", { name: "Ya pagué" }).click();
  await expect(cliente.getByText("Todavía no vemos tu pago")).toBeVisible();
  await cliente.getByRole("button", { name: /Simular pago/ }).click();
  await expect(cliente.getByText("¡Pago recibido por $500.00!")).toBeVisible();
  await cabe(cliente);
  await sinErroresDeAccesibilidad(cliente);

  await page.reload();
  await page.getByRole("button", { name: /Solicitar pago de “Liquidación”/ }).click();
  await expect(page.getByText("por cobrar", { exact: true })).toBeVisible();

  for (const vista of ["Pagos", "Pedidos", "Cuenta", "+ Nuevo pedido"]) {
    await page.getByRole("link", { name: vista, exact: true }).click();
    await expect(page.getByRole("link", { name: vista, exact: true })).toHaveAttribute("aria-current", "page");
    await expect(page.getByText("Cargando…")).toHaveCount(0);
    await cabe(page);
    await sinErroresDeAccesibilidad(page);
  }
  // La acción de cada pago se ve sin desplazarse de lado
  await page.getByRole("link", { name: "Pagos", exact: true }).click();
  const devolver = page.getByRole("button", { name: /Devolver el pago/ }).first();
  await devolver.scrollIntoViewIfNeeded();
  await expect(devolver).toBeInViewport({ ratio: 1 });
  await devolver.click();
  await sinErroresDeAccesibilidad(page);
  expect(errores).toEqual([]);
});

test("se puede crear y pagar solo con el teclado", async ({ page, isMobile }) => {
  test.skip(isMobile, "el teclado se revisa en la computadora");
  await entrar(page);
  const enlace = await crearPedido(page, "Eva Luna");
  const llegarA = async (nombre: RegExp) => {
    for (let i = 0; i < 40; i++) {
      await page.keyboard.press("Tab");
      const texto = await page.evaluate(() => {
        const e = document.activeElement as HTMLElement;
        return e.getAttribute("aria-label") ?? (e.closest("label") ?? e).textContent ?? "";
      });
      if (nombre.test(texto)) return;
    }
    throw new Error(`No se llega con el teclado a ${nombre}`);
  };
  await page.goto("/#/negocio/pedidos");
  await expect(page.getByRole("link", { name: /^TR-/ }).first()).toBeVisible();
  await llegarA(/^TR-/);
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: /Mesa de nogal/ })).toBeVisible();
  await page.goto(enlace);
  await expect(page.getByRole("radio", { name: "Escanear QR" })).toBeVisible();
  await llegarA(/^Escanear QR/);
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("radio", { name: "Cobro a mi celular" })).toBeChecked();
  await page.keyboard.press("ArrowLeft");
  await llegarA(/^Pagar \$500/);
  await page.keyboard.press("Enter");
  await expect(page.getByRole("img", { name: "Código QR CoDi para pagar" })).toBeVisible();
  await llegarA(/^Simular pago/);
  await page.keyboard.press("Enter");
  await expect(page.getByText("¡Pago recibido por $500.00!")).toBeVisible();
});

test("si la red se cae mientras espera, lo dice y el QR sigue ahí", async ({ page, context, isMobile }) => {
  test.skip(isMobile, "basta con revisarlo una vez");
  await entrar(page);
  await page.goto(await crearPedido(page, "Luz Paz"));
  await page.getByRole("button", { name: /^Pagar/ }).click();
  await expect(page.getByRole("img", { name: "Código QR CoDi para pagar" })).toBeVisible();
  await context.setOffline(true);
  await expect(page.getByText(/Sin conexión, reintentando/)).toBeVisible();
  await expect(page.getByRole("img", { name: "Código QR CoDi para pagar" })).toBeVisible();
  await context.setOffline(false);
  await expect(page.getByText(/Sin conexión/)).toHaveCount(0, { timeout: 10_000 });
});

test("en un celular chico el botón de pagar se ve sin bajar", async ({ page, isMobile }) => {
  test.skip(!isMobile, "es del celular");
  await page.setViewportSize({ width: 375, height: 667 });
  await entrar(page);
  const real = await crearPedido(page, "Ana Ruiz");
  for (const enlace of [real, "/#/demostracion"]) {
    await page.goto(enlace);
    // El aviso de modo simulado no sale en producción
    await page.addStyleTag({ content: ".aviso-simulado { display: none !important }" });
    await expect(page.getByRole("button", { name: /^Pagar/ })).toBeInViewport({ ratio: 1 });
  }
  await page.getByText("¿Primera vez con CoDi?").click();
  await cabe(page);
  await sinErroresDeAccesibilidad(page);
});

test("un negocio nuevo llega a su primer pedido", async ({ page, isMobile }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Registrar mi negocio" }).first().click();
  await page.getByLabel("Nombre del negocio").fill("Flores Lupita");
  await page.getByLabel("Correo").fill(`lupita-${isMobile ? "cel" : "pc"}-${Date.now()}@ejemplo.mx`);
  await page.getByLabel("Contraseña").fill("flores-2026");
  await sinErroresDeAccesibilidad(page);
  await page.getByRole("button", { name: "Crear mi cuenta" }).click();
  await expect(page.getByRole("heading", { name: "Primeros pasos" })).toBeVisible();
  await cabe(page);
  await sinErroresDeAccesibilidad(page);
  await page.getByRole("link", { name: "Crear mi primer pedido" }).click();
  await page.getByLabel("Cliente", { exact: true }).fill("Ana Ruiz");
  await page.getByLabel("Total (MXN)").fill("1000");
  await page.getByLabel("Descripción").fill("Arreglo para boda");
  await cabe(page);
  await sinErroresDeAccesibilidad(page);
  await page.getByRole("button", { name: "Crear pedido" }).click();
  await expect(page.getByRole("link", { name: "Mandar por WhatsApp" })).toBeVisible();
  await cabe(page);
  await sinErroresDeAccesibilidad(page);
  await page.getByRole("link", { name: "Resumen", exact: true }).click();
  await expect(page.getByText("$300.00 por pagar ahora")).toBeVisible();
  await sinErroresDeAccesibilidad(page);
});
