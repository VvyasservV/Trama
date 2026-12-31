// La demostración corre aquí, en la memoria del navegador. No llama al servidor ni a pey, así que un pago
// simulado no puede confundirse con dinero real ni aparecer en el panel de un negocio.
import { ApiError, pesos, type ApiCliente, type Cobro, type Etapa, type Pedido } from "./api";

const ESPERA = 900; // lo suficiente para que se vea cómo se prepara un cobro
const NOTAS: Record<number, string> = { 2: "La mesa ya está armada; falta el acabado.", 3: "La mesa está lista para entregar." };

const etapa = (orden: number, nombre: string, monto: string, al_pagar: string): Etapa => ({
  orden, nombre, al_pagar, monto, pagado: "0.00", restante: monto, a_cobrar: monto, liquidada: null, cobro: null,
  estado: orden === 1 ? "por_cobrar" : "pendiente",
});

function estadoDe(etapas: Etapa[]) {
  if (etapas.every((e) => e.estado === "pagada")) return "Liquidado";
  const ultima = etapas.filter((e) => e.estado === "pagada").pop();
  const toca = etapas.find((e) => e.estado === "por_cobrar")?.nombre.toLowerCase();
  if (!ultima) return `Esperando ${toca}`;
  return toca ? `${ultima.al_pagar} · por cobrar ${toca}` : ultima.al_pagar;
}

/** `hasta` la deja empezada: con el primer QR a la vista o con el primer pago hecho. */
export function crearServidorDemo(negocio: string, expiracionSeg: number, hasta?: "qr" | "pago"): ApiCliente {
  const ahora = () => new Date().toISOString();
  let cobros = 0;
  let version = 0;
  let p: Pedido = {
    version: "0", id: null, folio: "TR-001", token: "demostracion", cliente: "Andrea",
    descripcion: "Mesa de comedor de nogal a la medida, 1.80 × 0.90 m, acabado natural",
    total: "12000.00", cobrado: "0.00", por_cobrar: "12000.00", estado: "Esperando anticipo", liquidado: false,
    cancelado: false, demo: true, precio_demo: null, creado: ahora(), negocio, puede_cobrar: true,
    etapas: [
      etapa(1, "Anticipo", "3600.00", "En producción"),
      etapa(2, "Avance de producción", "4800.00", "Lista para entregar"),
      etapa(3, "Liquidación", "3600.00", "Entregado"),
    ],
    avances: [{ fecha: ahora(), tipo: "creado", texto: `Pedido creado. Primer pago: Anticipo por ${pesos("3600")}.` }],
  };

  const guardar = (orden: number, cambio: Partial<Etapa>, tipo?: string, texto?: string) => {
    const etapas = p.etapas.map((e) => (e.orden === orden ? { ...e, ...cambio } : e));
    const cobrado = etapas.reduce((a, e) => a + Number(e.pagado), 0);
    p = {
      ...p, etapas, version: String(++version), estado: estadoDe(etapas), liquidado: etapas.every((e) => e.estado === "pagada"),
      cobrado: cobrado.toFixed(2), por_cobrar: (Number(p.total) - cobrado).toFixed(2),
      avances: texto && tipo ? [{ fecha: ahora(), tipo, texto }, ...p.avances] : p.avances,
    };
    return p;
  };
  const leer = () => {
    const e = p.etapas.find((x) => x.cobro?.estado === "pendiente" && new Date(x.cobro.expira).getTime() <= Date.now());
    return e ? guardar(e.orden, { cobro: { ...e.cobro!, estado: "expirado" } }) : p;
  };
  const buscar = (cual: (e: Etapa) => boolean) => {
    const e = leer().etapas.find(cual);
    if (!e) throw new ApiError("Esa etapa no se puede pagar ahora. Empieza de nuevo la demostración.", 400);
    return e;
  };
  const esperar = () => new Promise((listo) => setTimeout(listo, ESPERA));

  const crearCobro = (orden: number, metodo: Cobro["metodo"], telefono: string | null) => {
    const e = buscar((x) => x.orden === orden && x.estado === "por_cobrar");
    const cobro: Cobro = {
      id: ++cobros, metodo, estado: "pendiente", monto: e.a_cobrar, creado: ahora(), pagado: null, qr_image: null,
      expira: new Date(Date.now() + expiracionSeg * 1000).toISOString(), telefono: telefono?.slice(-4) ?? null,
      qr_string: metodo === "qr" ? "Demostración de Trama. Este código no cobra." : null,
    };
    return guardar(orden, { cobro });
  };
  const pagar = (cobroId: number) => {
    const e = buscar((x) => x.cobro?.id === cobroId && x.cobro.estado === "pendiente");
    guardar(e.orden, { estado: "pagada", pagado: e.monto, restante: "0.00", liquidada: ahora(), cobro: null }, "pago",
      `Pago recibido con CoDi: ${e.nombre} por ${pesos(e.monto)}. Estado: ${e.al_pagar}.`);
  };
  if (hasta) crearCobro(1, "qr", null);
  if (hasta === "pago") pagar(1);

  return {
    pedido: async () => leer(),
    estado: async () => ({ version: leer().version }),
    comprobar: async () => leer(),
    cobrar: async (_token, orden, metodo, telefono) => {
      await esperar();
      return crearCobro(orden, metodo, telefono);
    },
    simularPago: async (cobroId) => {
      await esperar();
      pagar(cobroId);
      return { ok: true };
    },
    demoAvanzar: async () => {
      const e = buscar((x) => x.estado === "pendiente");
      return guardar(e.orden, { estado: "por_cobrar" }, "etapa",
        `Listo para cobrar: ${e.nombre} por ${pesos(e.monto)}. Nota del negocio: ${NOTAS[e.orden]}`);
    },
  };
}
