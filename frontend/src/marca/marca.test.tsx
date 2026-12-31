import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, test, vi } from "vitest";
import App from "../App";
import Cliente from "../Cliente";
import { CONFIG, pedido, servidor } from "../pruebas";
import { contraste } from "./color";
import CATALOGO from "./opciones.json";
import LISTOS from "./estilos.json";
import { legible, masUsados, paletaDe } from "./paleta";
import { conEstilo, juntar, MARCA_BASE, noSeLee, variablesDe, type Parcial } from "./tema";

const raiz = document.documentElement;
const conMarca = (cambio: Parcial) => pedido(null, { marca: juntar(MARCA_BASE, cambio) });
const abrir = async (p = conMarca({})) => {
  vi.useFakeTimers();
  servidor({ "GET /api/p/tok": [200, p] });
  const r = render(<Cliente token="tok" config={CONFIG} />);
  await act(() => vi.advanceTimersByTimeAsync(0));
  return r;
};
afterEach(() => localStorage.clear());

describe("la página de pago", () => {
  test("sin personalizar se queda como siempre", async () => {
    await abrir(pedido(null));
    expect(raiz.className).toBe("");
    expect(raiz.getAttribute("style") ?? "").toBe("");
  });
  test("se viste con la marca del negocio y al salir se quita", async () => {
    const { unmount } = await abrir(conMarca({ colores: { acento: "#0B6E80" }, estilo: { tarjeta: "nota" }, textos: { saludo: "Hecho a mano", pie: "Lun a vie, 9 a 18 h" } }));
    expect(raiz.style.getPropertyValue("--acento")).toBe("#0B6E80");
    expect(raiz.classList.contains("e-tarjeta-nota")).toBe(true);
    screen.getByText("Hecho a mano");
    screen.getByText("Lun a vie, 9 a 18 h");
    unmount();
    expect(raiz.className).toBe("");
    expect(raiz.style.getPropertyValue("--acento")).toBe("");
  });
  test("el nombre del negocio siempre se ve, aunque tenga logo", async () => {
    await abrir(conMarca({ logo_url: "/api/imagenes/" + "a".repeat(32) }));
    expect(screen.getAllByText("Taller").length).toBeGreaterThan(1);
  });
  test("la espera de la segunda visita ya trae su estilo", async () => {
    const { unmount } = await abrir(conMarca({ estilo: { carga: "telar" } }));
    unmount();
    vi.stubGlobal("fetch", () => new Promise(() => {}));
    render(<Cliente token="tok" config={CONFIG} />);
    expect(raiz.classList.contains("e-carga-telar")).toBe(true);
    screen.getByText("Cargando tu pedido…");
  });
  test("la bienvenida sale una vez por visita", async () => {
    const p = conMarca({ estilo: { bienvenida: "cortina" } });
    const { unmount } = await abrir(p);
    expect(document.querySelector(".bienvenida")).not.toBeNull();
    unmount();
    await abrir(p);
    expect(document.querySelector(".bienvenida")).toBeNull();
  });
});

describe("los colores", () => {
  const PISO = ["--fondo", "--blanco", "--fondo-hundido"];
  const TEXTOS = ["--tinta", "--gris", "--gris-claro", "--nogal", "--verde", "--verde-oscuro"];
  test.each(LISTOS.map((l) => [l.nombre, l.marca as Parcial] as const))("%s se lee completo", (_, listo) => {
    const m = conEstilo(MARCA_BASE, listo);
    expect(noSeLee(m.colores)).toEqual([]);
    const v = variablesDe(m);
    for (const t of TEXTOS) for (const f of PISO) expect(contraste(v[t], v[f]), `${t} sobre ${f}`).toBeGreaterThanOrEqual(4.5);
    for (const [t, f] of [["--exito", "--fondo"], ["--exito", "--blanco"], ["--exito", "--exito-fondo"], ["--sobre-exito", "--exito"], ["--ambar", "--ambar-fondo"], ["--rojo", "--blanco"]]) {
      expect(contraste(v[t], v[f]), `${t} sobre ${f}`).toBeGreaterThanOrEqual(4.5);
    }
  });
  test("lo pagado sigue siendo verde con cualquier paleta", () => {
    for (const l of LISTOS) {
      const [r, g, b] = [1, 3, 5].map((i) => parseInt(variablesDe(conEstilo(MARCA_BASE, l.marca as Parcial))["--exito"].slice(i, i + 2), 16));
      expect(g, l.nombre).toBeGreaterThan(Math.max(r, b));
    }
  });
  test("lo ilegible se avisa y se arregla sin tocar el color de la marca", () => {
    const mala = { ...MARCA_BASE.colores, tinta: "#EEEEEE", acento: "#FFE600", sobre_acento: "#FFFFFF" };
    expect(noSeLee(mala)).toHaveLength(2);
    expect(noSeLee(legible(mala))).toEqual([]);
    expect(legible(mala).acento).toBe("#FFE600");
  });
  test("saca los colores vivos de un logo", () => {
    const pixeles = (color: number[], n: number) => Array.from({ length: n }, () => [...color, 255]).flat();
    const datos = new Uint8ClampedArray([...pixeles([255, 255, 255], 90), ...pixeles([200, 30, 40], 20), ...pixeles([20, 60, 180], 10)]);
    expect(masUsados(datos)).toEqual(["#C81E28", "#143CB4"]);
    for (const oscura of [false, true]) expect(noSeLee(paletaDe("#C81E28", "#143CB4", oscura))).toEqual([]);
  });
});

test("un estilo listo respeta el logo, la foto y los textos", () => {
  const mio = juntar(MARCA_BASE, { logo_url: "/logo", foto_url: "/foto", textos: { pie: "Mi horario" }, estilo: { tarjeta: "nota" } });
  const m = conEstilo(mio, { colores: { acento: "#112233" } });
  expect([m.logo_url, m.foto_url, m.textos.pie, m.colores.acento, m.estilo.tarjeta]).toEqual(["/logo", "/foto", "Mi horario", "#112233", "solida"]);
});

describe("el editor", () => {
  const CUENTA = { nombre: "Taller", principal: true, giro: "", correo: null, rfc: "", webhook_ruta: "", webhook_listo: true, llave_lista: true };
  const RUTAS = {
    "GET /api/config": [200, CONFIG], "GET /api/negocio/cuenta": [200, CUENTA], "GET /api/negocio/marca": [200, MARCA_BASE],
  } as Parameters<typeof servidor>[0];
  const entrar = async (rutas = RUTAS) => {
    sessionStorage.setItem("trama_negocio", "t");
    window.location.hash = "#/negocio/marca";
    const s = servidor(rutas);
    const r = render(<App />);
    await screen.findByRole("heading", { name: "Estilos listos" }, { timeout: 4000 });
    return { ...s, ...r };
  };
  const boton = (name: string) => screen.getByRole("button", { name });

  test("cada opción del catálogo está en alguna sección", async () => {
    await entrar();
    const vistas = new Set<string>();
    const secciones = screen.getByRole("navigation", { name: "Qué quieres cambiar" }).querySelectorAll("button");
    for (const s of secciones) {
      fireEvent.click(s);
      screen.queryAllByRole("group").forEach((g) => vistas.add(g.getAttribute("aria-label")!));
    }
    // Estas salen cuando ya hay foto, dibujo o marca de agua
    const despues = ["Forma de la foto", "Marco de la foto", "Filtro de la foto", "Movimiento de la foto", "Forma del logo", "Tamaño del logo", "Color del dibujo", "Acomodo"];
    const faltan = Object.values(CATALOGO).flatMap((g) => Object.values(g)).map((c) => c.titulo).filter((t) => !vistas.has(t) && !despues.includes(t));
    expect(faltan).toEqual([]);
  });
  test("guarda lo que se eligió", async () => {
    let enviado: unknown;
    await entrar({ ...RUTAS, "PUT /api/negocio/marca": (o) => { enviado = JSON.parse(o.body as string); return [200, enviado]; } });
    fireEvent.click(boton("Joyería"));
    fireEvent.click(boton("Recuadros"));
    fireEvent.click(boton("Cristal"));
    fireEvent.click(boton("Guardar diseño"));
    await screen.findByText(/tus clientes ya ven/);
    expect(enviado).toMatchObject({ colores: { acento: "#D4AF62" }, estilo: { tarjeta: "cristal", paso_forma: "rombo" } });
  });
  test("lo que no se ha guardado sigue ahí al volver", async () => {
    const { unmount } = await entrar();
    fireEvent.click(boton("Talavera"));
    unmount();
    await entrar();
    expect((boton("Guardar diseño") as HTMLButtonElement).disabled).toBe(false);
    fireEvent.click(boton("Deshacer"));
    expect((boton("Guardar diseño") as HTMLButtonElement).disabled).toBe(true);
  });
});
