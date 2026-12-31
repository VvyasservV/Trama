import type { Marca } from "./marca/tema";

export interface Cobro {
  id: number;
  metodo: "qr" | "push";
  estado: "creando" | "pendiente" | "pagado" | "expirado" | "reemplazado" | "sin_respuesta" | "fallido";
  monto: string;
  creado: string;
  expira: string;
  pagado: string | null;
  qr_string: string | null;
  qr_image: string | null;
  telefono: string | null; // últimos 4 dígitos
}

export interface Etapa {
  orden: number;
  nombre: string;
  al_pagar: string;
  monto: string;
  pagado: string;
  restante: string;
  estado: "pendiente" | "por_cobrar" | "pagada";
  liquidada: string | null;
  a_cobrar: string;
  cobro: Cobro | null;
}

export interface Complemento {
  etapa: string;
  fecha_pago: string;
  forma_pago: string;
  moneda: string;
  id_documento: string;
  serie_folio: string;
  num_parcialidad: number;
  saldo_anterior: string;
  importe_pagado: string;
  saldo_insoluto: string;
  clave_rastreo: string | null;
}

export interface Pedido {
  version: string;
  id: number | null;
  folio: string;
  token: string;
  cliente: string;
  descripcion: string;
  total: string;
  cobrado: string;
  por_cobrar: string;
  estado: string;
  liquidado: boolean;
  cancelado: boolean;
  demo: boolean;
  precio_demo: string | null;
  creado: string;
  negocio: string;
  puede_cobrar: boolean; // falso si el negocio aún no conecta su cuenta de pey
  etapas: Etapa[];
  avances: { fecha: string; tipo: string; texto: string }[];
  marca?: Marca | null; // el aspecto que eligió el negocio; sin él, el de Trama
  factura?: {
    uuid: string; serie_folio: string; fecha: string; metodo_pago: string; moneda: string;
    total: string; receptor_rfc: string; receptor_nombre: string;
  } | null;
  complementos?: Complemento[];
  avisos_factura?: string[];
}

export interface ResumenPedido {
  id: number;
  folio: string;
  cliente: string;
  descripcion: string;
  total: string;
  cobrado: string;
  estado: string;
  liquidado: boolean;
  demo: boolean;
  creado: string;
  con_factura: boolean;
}

export interface Config {
  negocio: string;
  simulado: boolean;
  limite_cobro: string;
  expiracion_seg: number;
  contacto_privacidad: string;
}

export interface PagoAdmin {
  id: number; folio: string; etapa: string; cliente: string; monto: string; pagado: string; extra: boolean;
  motivo: string | null; por_devolver: string; devolvible: string; devuelto: string;
  devoluciones: { id: number; monto: string; clave_rastreo: string | null; fecha: string | null; se_puede_deshacer: boolean }[];
  clabe: string | null; clabe_disponible: boolean; clave_rastreo: string | null;
}

export interface CuentaNegocio {
  nombre: string;
  principal: boolean;
  giro: string;
  correo: string | null;
  rfc: string;
  webhook_ruta: string;
  webhook_listo: boolean;
  llave_lista: boolean;
}

export interface Registro {
  nombre: string;
  giro: string;
  correo: string;
  clave: string;
}

export class ApiError extends Error {
  /** Código HTTP; 0 si no hubo respuesta. */
  constructor(mensaje: string, readonly status = 0) {
    super(mensaje);
  }
}

async function pedir<T>(ruta: string, opciones: RequestInit = {}): Promise<T> {
  let resp: Response;
  try {
    resp = await fetch(ruta, opciones);
  } catch {
    throw new ApiError("No hay conexión con el servidor. Revisa tu internet.");
  }
  if (!resp.ok) {
    let mensaje = `Error ${resp.status}`;
    try {
      const d = await resp.json();
      if (typeof d.detail === "string") mensaje = d.detail;
      else if (Array.isArray(d.detail)) mensaje = "Revisa los datos del formulario";
    } catch {
      /* sin JSON */
    }
    throw new ApiError(mensaje, resp.status);
  }
  return resp.json() as Promise<T>;
}

const AL_VENCER = "trama:sesion-vencida";
/** Avisa cuando el servidor rechaza una sesión del panel. Regresa la función para dejar de escuchar. */
export function alVencerSesion(f: (token: string) => void) {
  const oir = (e: Event) => f((e as CustomEvent<string>).detail);
  window.addEventListener(AL_VENCER, oir);
  return () => window.removeEventListener(AL_VENCER, oir);
}

async function conSesion<T>(token: string, f: () => Promise<T>): Promise<T> {
  try {
    return await f();
  } catch (e) {
    if (e instanceof ApiError && e.status === 401) window.dispatchEvent(new CustomEvent(AL_VENCER, { detail: token }));
    throw e;
  }
}

const json = (metodo: string, cuerpo: unknown, token?: string): RequestInit => ({
  method: metodo,
  headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
  body: JSON.stringify(cuerpo),
});

export const api = {
  config: () => pedir<Config>("/api/config"),
  // Cliente (público)
  pedido: (token: string) => pedir<Pedido>(`/api/p/${token}`),
  estado: (token: string) => pedir<{ version: string }>(`/api/p/${token}/estado`),
  comprobar: (token: string, orden: number) => pedir<Pedido>(`/api/p/${token}/etapas/${orden}/comprobar`, { method: "POST" }),
  cobrar: (token: string, orden: number, metodo: "qr" | "push", telefono: string | null, reemplazar = false) =>
    pedir<Pedido>(`/api/p/${token}/etapas/${orden}/cobro`, json("POST", { metodo, telefono, reemplazar })),
  demoAvanzar: (token: string) => pedir<Pedido>(`/api/p/${token}/demo/avanzar`, { method: "POST" }),
  simularPago: (cobroId: number) => pedir<{ ok: boolean }>(`/api/simulador/pagar/${cobroId}`, { method: "POST" }),
  // Cuentas de negocio
  registro: (datos: Registro) => pedir<{ token: string; nombre: string }>("/api/negocios/registro", json("POST", datos)),
  entrar: (correo: string, clave: string) =>
    pedir<{ token: string; nombre: string }>("/api/negocios/entrar", json("POST", { correo, clave })),
  // Negocio (con contraseña o sesión)
  neg: {
    get: <T,>(ruta: string, token: string) =>
      conSesion(token, () => pedir<T>(`/api/negocio/${ruta}`, { headers: { Authorization: `Bearer ${token}` } })),
    post: <T,>(ruta: string, token: string, cuerpo: unknown = {}) =>
      conSesion(token, () => pedir<T>(`/api/negocio/${ruta}`, json("POST", cuerpo, token))),
    put: <T,>(ruta: string, token: string, cuerpo: unknown) =>
      conSesion(token, () => pedir<T>(`/api/negocio/${ruta}`, json("PUT", cuerpo, token))),
    subir: <T,>(ruta: string, token: string, archivo: File) => {
      const fd = new FormData();
      fd.append("archivo", archivo, archivo.name);
      return conSesion(token, () =>
        pedir<T>(`/api/negocio/${ruta}`, { method: "POST", body: fd, headers: { Authorization: `Bearer ${token}` } }));
    },
    quitar: <T,>(ruta: string, token: string) =>
      conSesion(token, () => pedir<T>(`/api/negocio/${ruta}`, { method: "DELETE", headers: { Authorization: `Bearer ${token}` } })),
    imagen: (token: string, imagen: Blob) => conSesion(token, () => pedir<{ url: string }>("/api/negocio/imagenes", {
      method: "POST", body: imagen, headers: { Authorization: `Bearer ${token}`, "Content-Type": imagen.type } })),
    descargar: (ruta: string, token: string, nombre: string) => conSesion(token, async () => {
      const r = await fetch(`/api/negocio/${ruta}`, { headers: { Authorization: `Bearer ${token}` } })
        .catch(() => { throw new ApiError("No hay conexión con el servidor. Revisa tu internet."); });
      if (!r.ok) throw new ApiError("No se pudo descargar", r.status);
      const url = URL.createObjectURL(await r.blob());
      const a = Object.assign(document.createElement("a"), { href: url, download: nombre });
      a.click();
      URL.revokeObjectURL(url);
    }),
  },
};

export const pesos = (v: string | number) =>
  Number(v).toLocaleString("es-MX", { style: "currency", currency: "MXN" });

export const fechaCorta = (iso: string) =>
  new Date(iso).toLocaleString("es-MX", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

export const almacen = {
  // El almacenamiento del navegador puede fallar (modo privado); nunca es crítico
  leer(clave: string): string | null {
    try {
      return sessionStorage.getItem(clave);
    } catch {
      return null;
    }
  },
  guardar(clave: string, valor: string | null) {
    try {
      if (valor === null) sessionStorage.removeItem(clave);
      else sessionStorage.setItem(clave, valor);
    } catch {
      /* sin almacenamiento */
    }
  },
};

export async function copiar(texto: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(texto);
    return true;
  } catch {
    return false; // sin permiso, o la página no va por HTTPS
  }
}

/** Lo que usa la página de pago. La demostración trae su propia versión, que no sale del navegador. */
export type ApiCliente = Pick<typeof api, "pedido" | "estado" | "comprobar" | "cobrar" | "demoAvanzar" | "simularPago">;
