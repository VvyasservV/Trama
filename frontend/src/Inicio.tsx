import { useEffect, useState } from "react";
import { api, pesos, type Config } from "./api";
import { Check } from "./Cliente";

type EtapaEjemplo = { nombre: string; nota: string; monto: number; al_pagar: string; estado: "hecho" | "toca" | "pendiente" };
type Ejemplo = { id: string; tipo: string; pedido: string; folio: string; color: string; etapas: EtapaEjemplo[] };

// Pedidos de ejemplo para la portada; solo ilustran, no salen de la base de datos
const EJEMPLOS: Ejemplo[] = [
  {
    id: "muebles", tipo: "Muebles", pedido: "Mesa de nogal", folio: "TR-001", color: "#9a3412",
    etapas: [
      { nombre: "Anticipo", nota: "Pagado con CoDi · En producción", monto: 3600, al_pagar: "En producción", estado: "hecho" },
      { nombre: "Avance", nota: "Toca pagar", monto: 4800, al_pagar: "Lista para entregar", estado: "toca" },
      { nombre: "Liquidación", nota: "Al entregar", monto: 3600, al_pagar: "Entregado", estado: "pendiente" },
    ],
  },
  {
    id: "foto", tipo: "Fotografía", pedido: "Boda en Valle de Bravo", folio: "TR-014", color: "#1f6b58",
    etapas: [
      { nombre: "Apartado", nota: "Pagado con CoDi · Fecha reservada", monto: 8400, al_pagar: "Fecha reservada", estado: "hecho" },
      { nombre: "Día del evento", nota: "Toca pagar · en 2 partes", monto: 11200, al_pagar: "Evento cubierto", estado: "toca" },
      { nombre: "Entrega", nota: "Al entregar las fotos", monto: 8400, al_pagar: "Fotos entregadas", estado: "pendiente" },
    ],
  },
  {
    id: "solar", tipo: "Instalaciones", pedido: "Paneles solares 6 kW", folio: "TR-027", color: "#1d4e78",
    etapas: [
      { nombre: "Anticipo", nota: "Pagado con CoDi · Material pedido", monto: 48000, al_pagar: "Material pedido", estado: "hecho" },
      { nombre: "Instalación", nota: "Toca pagar · en 5 partes", monto: 38400, al_pagar: "Instalado", estado: "toca" },
      { nombre: "Arranque", nota: "Al conectar", monto: 9600, al_pagar: "Funcionando", estado: "pendiente" },
    ],
  },
  {
    id: "fabrica", tipo: "Fabricación", pedido: "500 bolsas de lona con logo", folio: "TR-033", color: "#7a4f0a",
    etapas: [
      { nombre: "Anticipo", nota: "Pagado con CoDi · En producción", monto: 22500, al_pagar: "En producción", estado: "hecho" },
      { nombre: "Liquidación", nota: "Toca pagar · en 3 partes", monto: 22500, al_pagar: "Lista para enviar", estado: "toca" },
    ],
  },
  {
    id: "remodelacion", tipo: "Remodelación", pedido: "Cocina integral", folio: "TR-041", color: "#4d5b1e",
    etapas: [
      { nombre: "Anticipo", nota: "Pagado con CoDi · Diseño aprobado", monto: 26000, al_pagar: "Diseño aprobado", estado: "hecho" },
      { nombre: "Fabricación", nota: "Toca pagar · en 3 partes", monto: 20800, al_pagar: "En fabricación", estado: "toca" },
      { nombre: "Instalación", nota: "Al instalar", monto: 5200, al_pagar: "Instalada", estado: "pendiente" },
    ],
  },
  {
    id: "joyeria", tipo: "Joyería", pedido: "Anillo de compromiso", folio: "TR-052", color: "#0e5e6f",
    etapas: [
      { nombre: "Apartado", nota: "Pagado con CoDi · Piedra apartada", monto: 7500, al_pagar: "Piedra apartada", estado: "hecho" },
      { nombre: "Liquidación", nota: "Toca pagar · en 3 partes", monto: 17500, al_pagar: "Listo para recoger", estado: "toca" },
    ],
  },
  {
    id: "eventos", tipo: "Eventos", pedido: "Banquete para 120 personas", folio: "TR-063", color: "#8c1d3b",
    etapas: [
      { nombre: "Reservación", nota: "Pagado con CoDi · Fecha apartada", monto: 15000, al_pagar: "Fecha apartada", estado: "hecho" },
      { nombre: "Menú confirmado", nota: "Toca pagar · en 4 partes", monto: 25000, al_pagar: "Menú confirmado", estado: "toca" },
      { nombre: "Día del evento", nota: "El día del evento", monto: 10000, al_pagar: "Evento servido", estado: "pendiente" },
    ],
  },
  {
    id: "web", tipo: "Diseño web", pedido: "Tienda en línea", folio: "TR-078", color: "#374151",
    etapas: [
      { nombre: "Arranque", nota: "Pagado con CoDi · En diseño", monto: 9000, al_pagar: "En diseño", estado: "hecho" },
      { nombre: "Diseño aprobado", nota: "Toca pagar · en 2 partes", monto: 12000, al_pagar: "En desarrollo", estado: "toca" },
      { nombre: "Publicación", nota: "Al publicar", monto: 9000, al_pagar: "Publicada", estado: "pendiente" },
    ],
  },
];

export default function Inicio({ config }: { config: Config }) {
  const [tipo, setTipo] = useState(0);
  const ej = EJEMPLOS[tipo];
  const total = ej.etapas.reduce((a, e) => a + e.monto, 0);
  const pagado = ej.etapas.filter((e) => e.estado === "hecho").reduce((a, e) => a + e.monto, 0);
  const [codigo, setCodigo] = useState("");

  // El acento (el 10% de la paleta) vive en <html> para que lo tome toda la página; al salir de la portada se quita
  useEffect(() => {
    document.documentElement.style.setProperty("--acento", ej.color);
  }, [ej.color]);
  useEffect(() => () => { document.documentElement.style.removeProperty("--acento"); }, []);
  const [cargando, setCargando] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const probar = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setCargando(true);
    try {
      const d = await api.demo(codigo);
      window.location.hash = `#/p/${d.token}`;
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setCargando(false);
    }
  };

  // El sitio usa rutas con #, así que en vez de un ancla bajamos al formulario a mano
  const irADemo = () => {
    const suave = !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    document.getElementById("probar")?.scrollIntoView({ behavior: suave ? "smooth" : "auto", block: "center" });
    document.getElementById("codigo-prueba")?.focus({ preventScroll: true });
  };

  return (
    <>
      <section className="hero">
        <div className="entrada">
          <h1>Cobra tus pedidos <em>por etapas</em>, con CoDi</h1>
          <p className="subtitulo">
            Anticipo, avance y liquidación. Le mandas a tu cliente un enlace, paga cada etapa desde la app de su banco y
            el pedido avanza solo. Sin terminal, sin comisión por cobro y con los datos de cada complemento de pago listos
            para tu contador.
          </p>
          <div className="hero-acciones">
            {config.demo && (
              <button className="boton-principal" type="button" onClick={irADemo}>Pruébalo como cliente</button>
            )}
            <a className="boton-secundario" href="#/negocio">Entrar al panel</a>
          </div>
        </div>

        <div className="hero-lado entrada" style={{ animationDelay: "90ms" }}>
          <div className="tipos" role="radiogroup" aria-label="¿Qué vendes?">
            <span className="tipos-titulo" aria-hidden="true">¿Qué vendes?</span>
            {EJEMPLOS.map((e, i) => (
              <button key={e.id} type="button" role="radio" aria-checked={i === tipo}
                className={`tipo${i === tipo ? " activo" : ""}`} onClick={() => setTipo(i)}>
                {e.tipo}
              </button>
            ))}
          </div>
          <div className="hero-pila">
            <div className="hero-muestra" aria-live="polite">
              <div key={ej.id} className="muestra-cambio">
                <div className="muestra-cabeza">
                  <strong>{ej.pedido}</strong>
                  <span>Pedido {ej.folio}</span>
                </div>
                <ul className="muestra-etapas">
                  {ej.etapas.map((et, i) => (
                    <li key={et.nombre} className={et.estado}>
                      <span className="muestra-marca" aria-hidden="true">{et.estado === "hecho" ? <Check dibujar /> : i + 1}</span>
                      <span>{et.nombre}<small>{et.nota}</small></span>
                      <span>{pesos(et.monto).replace(".00", "")}</span>
                    </li>
                  ))}
                </ul>
              </div>
              <div className="barra-progreso" aria-hidden="true"><div style={{ "--avance": pagado / total } as React.CSSProperties} /></div>
              <div className="muestra-pie">
                <span>Pagado {pesos(pagado).replace(".00", "")}</span><span>de {pesos(total).replace(".00", "")}</span>
              </div>
            </div>
          </div>
        </div>
      </section>

      <div className="banda">
      <section key={ej.id} className="linea-ejemplo" aria-label="Cómo avanza el pedido de ejemplo">
        {ej.etapas.map((et, i) => (
          <div key={et.nombre} className="paso-ejemplo">
            <span className="paso-num">{i + 1}</span>
            <strong>{et.nombre} · {Math.round((et.monto / total) * 100)}%</strong>
            <span>Pago con CoDi → “{et.al_pagar}”</span>
          </div>
        ))}
      </section>

      <div className="rejilla-2">
        {config.demo && (
          <form className="tarjeta demo" id="probar" onSubmit={probar}>
            <h2>Pruébalo como cliente</h2>
            <p>
              Abre un pedido de muestra: una mesa de nogal de $12,000 en tres etapas. Para que la prueba no cueste, cada
              etapa se cobra en {pesos(config.precio_demo ?? "1")} con CoDi real y se avisa en pantalla.
            </p>
            <label className="campo">
              Código de prueba
              <input id="codigo-prueba" value={codigo} onChange={(e) => setCodigo(e.target.value)} autoComplete="off" required />
            </label>
            <button className="boton-principal" disabled={cargando || !codigo.trim()}>
              {cargando ? "Abriendo…" : "Abrir pedido de muestra"}
            </button>
            {error && <p className="texto-error" role="alert">{error}</p>}
          </form>
        )}
        <section className="tarjeta">
          <h2>¿Tienes un negocio?</h2>
          <ul className="incluye">
            <li>Crea el pedido y divídelo en las etapas que quieras.</li>
            <li>Comparte el enlace; tu cliente ve el avance y paga cuando toca.</li>
            <li>Etapas grandes se cobran en partes para respetar el tope de CoDi de cada banco.</li>
            <li>Sube la factura PPD y Trama calcula parcialidad y saldos de cada complemento de pago.</li>
            <li>Exporta todo a Excel para tu contador.</li>
          </ul>
          <a className="boton-secundario" href="#/negocio">Entrar al panel</a>
        </section>
      </div>
      </div>
    </>
  );
}
