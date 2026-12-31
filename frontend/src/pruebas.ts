// Lo que jsdom no trae y un servidor de mentira para las pruebas
import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach, vi } from "vitest";
import type { Config, Pedido } from "./api";

export let tactil = false;
export const usarTactil = (v: boolean) => { tactil = v; };

beforeEach(() => {
  tactil = false;
  sessionStorage.clear();
  window.location.hash = "";
  window.scrollTo = () => {};
  window.matchMedia = ((q: string) => ({ matches: q.includes("coarse") && tactil })) as typeof window.matchMedia;
  HTMLCanvasElement.prototype.getContext = (() => null) as typeof HTMLCanvasElement.prototype.getContext;
  ocultar(false);
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

export function ocultar(oculta: boolean) {
  Object.defineProperty(document, "hidden", { configurable: true, value: oculta });
  document.dispatchEvent(new Event("visibilitychange"));
}

type Respuesta = [number, unknown] | "sin red";
/** Contesta según «MÉTODO ruta» y anota lo que se pidió. */
export function servidor(rutas: Record<string, Respuesta | ((opciones: RequestInit) => Respuesta)>) {
  const pedidas: string[] = [];
  vi.stubGlobal("fetch", async (ruta: string, opciones: RequestInit = {}) => {
    const clave = `${opciones.method ?? "GET"} ${ruta}`;
    pedidas.push(clave);
    const r = rutas[clave];
    if (!r) throw new Error(`Ruta sin respuesta en la prueba: ${clave}`);
    const resp = typeof r === "function" ? r(opciones) : r;
    if (resp === "sin red") throw new TypeError("Failed to fetch");
    return new Response(JSON.stringify(resp[1]), { status: resp[0], headers: { "Content-Type": "application/json" } });
  });
  return { rutas, pedidas };
}

export const CONFIG: Config = {
  negocio: "Taller", simulado: false, demo: false, precio_demo: null, limite_cobro: "8000", expiracion_seg: 600,
  contacto_privacidad: "",
};

export function pedido(cobro: Partial<NonNullable<Pedido["etapas"][0]["cobro"]>> | null, extra: Partial<Pedido> = {}): Pedido {
  const ahora = Date.now();
  return {
    version: "v1", id: null, folio: "TR-001", token: "tok", cliente: "Ana", descripcion: "Mesa de nogal", total: "1000.00",
    cobrado: "0.00", por_cobrar: "1000.00", estado: "Esperando anticipo", liquidado: false, cancelado: false, demo: false,
    precio_demo: null, creado: new Date(ahora).toISOString(), negocio: "Taller", puede_cobrar: true, avances: [],
    etapas: [{
      orden: 1, nombre: "Anticipo", al_pagar: "En producción", monto: "1000.00", pagado: "0.00", restante: "1000.00",
      estado: "por_cobrar", liquidada: null, a_cobrar: "1000.00",
      cobro: cobro && {
        id: 7, metodo: "qr", estado: "pendiente", monto: "1000.00", creado: new Date(ahora).toISOString(),
        expira: new Date(ahora + 600_000).toISOString(), pagado: null, qr_string: "codi", qr_image: null, telefono: null, ...cobro,
      },
    }],
    ...extra,
  };
}
