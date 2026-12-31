import { useEffect, useMemo, useRef, useState } from "react";
import { api, pesos, type Config } from "./api";
import { Check } from "./Cliente";

type EtapaEjemplo = { nombre: string; monto: number; al_pagar: string; nota: string; estado: "hecho" | "toca" | "pendiente" };
type Ejemplo = { id: string; tipo: string; pedido: string; folio: string; color: string; etapas: EtapaEjemplo[] };
// [giro, pedido, color de acento, etapas: [nombre, monto, estado que ve el cliente al pagar, nota mientras está pendiente]]
type Giro = [string, string, string, [string, number, string, string?][]];

// Pedidos de ejemplo para la portada; solo ilustran, no salen de la base de datos.
// La primera etapa aparece pagada, la segunda es la que toca y el resto quedan pendientes.
const GIROS: Giro[] = [
  ["Muebles", "Mesa de nogal", "#9a3412", [["Anticipo", 3600, "En producción"], ["Avance", 4800, "Lista para entregar"], ["Liquidación", 3600, "Entregado", "Al entregar"]]],
  ["Fotografía", "Boda en Valle de Bravo", "#1f6b58", [["Apartado", 8400, "Fecha reservada"], ["Día del evento", 11200, "Evento cubierto"], ["Entrega", 8400, "Fotos entregadas", "Al entregar las fotos"]]],
  ["Instalaciones", "Paneles solares 6 kW", "#1d4e78", [["Anticipo", 48000, "Material pedido"], ["Instalación", 38400, "Instalado"], ["Arranque", 9600, "Funcionando", "Al conectar"]]],
  ["Fabricación", "500 bolsas de lona con logo", "#7a4f0a", [["Anticipo", 22500, "En producción"], ["Liquidación", 22500, "Lista para enviar"]]],
  ["Remodelación", "Cocina integral", "#4d5b1e", [["Anticipo", 26000, "Diseño aprobado"], ["Fabricación", 20800, "En fabricación"], ["Instalación", 5200, "Instalada", "Al instalar"]]],
  ["Joyería", "Anillo de compromiso", "#0e5e6f", [["Apartado", 7500, "Piedra apartada"], ["Liquidación", 17500, "Listo para recoger"]]],
  ["Eventos", "Banquete para 120 personas", "#8c1d3b", [["Reservación", 15000, "Fecha apartada"], ["Menú confirmado", 25000, "Menú confirmado"], ["Día del evento", 10000, "Evento servido", "El día del evento"]]],
  ["Diseño web", "Tienda en línea", "#374151", [["Arranque", 9000, "En diseño"], ["Diseño aprobado", 12000, "En desarrollo"], ["Publicación", 9000, "Publicada", "Al publicar"]]],
  ["Herrería", "Portón eléctrico de 4 m", "#a33a2a", [["Anticipo", 11000, "En fabricación"], ["Instalación", 9000, "Instalado"], ["Motor", 6000, "Funcionando", "Al automatizar"]]],
  ["Carpintería", "Clóset a la medida", "#6b4226", [["Anticipo", 9600, "Madera comprada"], ["Armado", 6400, "En armado"], ["Entrega", 4000, "Instalado", "Al instalar"]]],
  ["Costura", "Vestido de novia a la medida", "#9d174d", [["Anticipo", 9000, "Telas compradas"], ["Primera prueba", 7500, "En confección"], ["Entrega", 4500, "Listo", "Última prueba"]]],
  ["Pastelería", "Pastel de boda de 3 pisos", "#b45309", [["Apartado", 2400, "Fecha apartada"], ["Liquidación", 3600, "Entregado"]]],
  ["Construcción", "Ampliación de una recámara", "#57534e", [["Anticipo", 60000, "Obra iniciada"], ["Obra negra", 54000, "Obra negra lista"], ["Acabados", 36000, "Terminada", "Al terminar"]]],
  ["Hojalatería", "Restauración de un vocho", "#b91c1c", [["Anticipo", 15000, "En hojalatería"], ["Pintura", 12000, "Pintado"], ["Entrega", 8000, "Listo", "Al entregar"]]],
  ["Tapicería", "Sala de 3 piezas", "#7c2d12", [["Anticipo", 6000, "Tela elegida"], ["Liquidación", 9000, "Entregada"]]],
  ["Imprenta", "5,000 volantes y 10 lonas", "#0f766e", [["Anticipo", 3500, "Diseño aprobado"], ["Liquidación", 3500, "Impreso"]]],
  ["Uniformes", "Uniformes para 40 personas", "#1e3a5f", [["Anticipo", 14000, "Tallas confirmadas"], ["Bordado", 10000, "Bordados"], ["Entrega", 4000, "Entregados", "Al entregar"]]],
  ["Arquitectura", "Proyecto de casa habitación", "#334155", [["Anteproyecto", 25000, "Anteproyecto listo"], ["Proyecto ejecutivo", 45000, "Planos listos"], ["Permisos", 20000, "Licencia tramitada", "Al tramitar"]]],
  ["Video", "Video institucional de 3 min", "#155e75", [["Preproducción", 12000, "Guion aprobado"], ["Grabación", 16000, "Grabado"], ["Edición", 12000, "Entregado", "Al entregar el corte final"]]],
  ["Música", "Grupo versátil para boda", "#92400e", [["Apartado", 8000, "Fecha apartada"], ["Día del evento", 16000, "Tocado"]]],
  ["Decoración", "Decoración de XV años", "#be185d", [["Apartado", 6000, "Fecha apartada"], ["Montaje", 12000, "Montado"]]],
  ["Jardinería", "Jardín con riego automático", "#3f6212", [["Anticipo", 18000, "Material en obra"], ["Plantación", 14000, "Plantado"], ["Riego", 8000, "Funcionando", "Al probar el riego"]]],
  ["Vidrio y aluminio", "Canceles y ventanas", "#0e7490", [["Medición", 12000, "Medidas tomadas"], ["Fabricación", 16000, "Fabricados"], ["Instalación", 8000, "Instalados", "Al instalar"]]],
  ["Aire acondicionado", "3 minisplits instalados", "#0369a1", [["Anticipo", 30000, "Equipos pedidos"], ["Instalación", 15000, "Funcionando"]]],
  ["Software", "App a la medida", "#1f2937", [["Arranque", 40000, "En diseño"], ["Primera versión", 60000, "En pruebas"], ["Lanzamiento", 50000, "Publicada", "Al publicar"]]],
  ["Talavera", "Vajilla de 60 piezas", "#1d4ed8", [["Anticipo", 7200, "En el horno"], ["Liquidación", 10800, "Lista para enviar"]]],
  ["Ortodoncia", "Tratamiento con brackets", "#0c4a6e", [["Colocación", 9000, "Brackets puestos"], ["Ajustes", 12000, "En tratamiento"], ["Retiro", 6000, "Terminado", "Al retirar"]]],
  ["Cursos", "Diplomado de 4 módulos", "#155e3b", [["Inscripción", 4000, "Inscrito"], ["Módulos 1 y 2", 8000, "Cursando"], ["Módulos 3 y 4", 8000, "Terminado", "Al iniciar el módulo 3"]]],
  ["Mudanzas", "Mudanza CDMX a Monterrey", "#78350f", [["Apartado", 9000, "Fecha apartada"], ["Carga", 13500, "En camino"], ["Entrega", 4500, "Entregada", "Al descargar"]]],
  ["Taller mecánico", "Reparación de motor", "#991b1b", [["Diagnóstico", 2500, "Diagnosticado"], ["Refacciones", 9500, "En reparación"], ["Entrega", 6000, "Listo", "Al probarlo"]]],
  ["Impresión 3D", "50 prototipos de pieza", "#047857", [["Anticipo", 6000, "Modelo aprobado"], ["Liquidación", 6000, "Impresos"]]],
  ["Invernaderos", "Invernadero de 500 m²", "#365314", [["Anticipo", 70000, "Estructura pedida"], ["Montaje", 56000, "Montado"], ["Cubierta", 14000, "Listo para sembrar", "Al cubrir"]]],
  ["Tatuajes", "Tatuaje de espalda completa", "#27272a", [["Diseño", 3000, "Diseño listo"], ["Sesión 1", 5000, "Línea hecha"], ["Sesión 2", 5000, "Terminado", "En la última sesión"]]],
  ["Traducción", "Traducción de un libro", "#7f1d1d", [["Anticipo", 12000, "En traducción"], ["Entrega", 18000, "Entregado"]]],
];

export const NOMBRES_GIROS = GIROS.map(([tipo]) => tipo);

const EJEMPLOS: Ejemplo[] = GIROS.map(([tipo, pedido, color, etapas], g) => ({
  id: tipo, tipo, pedido, color, folio: `TR-${String(1 + g * 7).padStart(3, "0")}`,
  etapas: etapas.map(([nombre, monto, al_pagar, nota], i) => ({
    nombre, monto, al_pagar,
    estado: i === 0 ? "hecho" : i === 1 ? "toca" : "pendiente",
    nota: i === 0 ? `Pagado con CoDi · ${al_pagar}` : i === 1 ? "Toca pagar" : nota ?? "Al entregar",
  })),
}));

export default function Inicio({ config }: { config: Config }) {
  const [tipo, setTipo] = useState(0);
  const ej = EJEMPLOS[tipo];
  const limite = Number(config.limite_cobro) || 8000;
  const total = ej.etapas.reduce((a, e) => a + e.monto, 0);
  const pagado = ej.etapas.filter((e) => e.estado === "hecho").reduce((a, e) => a + e.monto, 0);
  const [codigo, setCodigo] = useState("");
  const carril = useRef<HTMLDivElement>(null);
  const suave = () => !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const mover = (dir: number) => {
    const c = carril.current;
    if (c) c.scrollBy({ left: dir * c.clientWidth * 0.8, behavior: suave() ? "smooth" : "auto" });
  };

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
            <a className="boton-principal" href="#/negocio/registro">Registrar mi negocio</a>
            {config.demo && (
              <button className="boton-secundario" type="button" onClick={irADemo}>Ver demostración</button>
            )}
          </div>
          <p className="letra-chica">¿Vienes a pagar? Abre el enlace que te mandó el negocio.</p>
        </div>

        <div className="hero-lado entrada" style={{ animationDelay: "90ms" }}>
          <div className="tipos">
            <div className="tipos-cabeza">
              <span className="tipos-titulo" id="tipos-titulo">¿Qué vendes? <span>{EJEMPLOS.length} giros</span></span>
              <div className="tipos-flechas">
                <button type="button" aria-label="Ver giros anteriores" onClick={() => mover(-1)}>
                  <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path d="M10 3L5 8l5 5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" /></svg>
                </button>
                <button type="button" aria-label="Ver más giros" onClick={() => mover(1)}>
                  <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path d="M6 3l5 5-5 5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" /></svg>
                </button>
              </div>
            </div>
            <div className="tipos-carril" ref={carril} role="radiogroup" aria-labelledby="tipos-titulo">
              {EJEMPLOS.map((e, i) => (
                <button key={e.id} type="button" role="radio" aria-checked={i === tipo}
                  className={`tipo${i === tipo ? " activo" : ""}`} onClick={() => setTipo(i)}>
                  {e.tipo}
                </button>
              ))}
            </div>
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
                      <span>{et.nombre}<small>{et.estado === "toca" && et.monto > limite ? `${et.nota} · en ${Math.ceil(et.monto / limite)} partes` : et.nota}</small></span>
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

      <ChatEjemplo key={ej.id} ej={ej} />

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
            <h2>Demostración</h2>
            <p>
              Mira lo que ve tu cliente al abrir su enlace. Es un pedido de muestra: una mesa de nogal de $12,000 en tres etapas. Para que la prueba no cueste, cada
              etapa se cobra en {pesos(config.precio_demo ?? "1")} con CoDi real y se avisa en pantalla.
            </p>
            <label className="campo">
              Código de prueba
              <input id="codigo-prueba" value={codigo} onChange={(e) => setCodigo(e.target.value)} autoComplete="off" required />
            </label>
            <button className="boton-secundario" disabled={cargando || !codigo.trim()}>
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
          <a className="boton-principal" href="#/negocio/registro">Registrar mi negocio</a>
        </section>
      </div>
      </div>
    </>
  );
}

type Mensaje = { de: "negocio" | "cliente" | "nota"; texto: string; enlace?: string; hora: string };

function mensajesDe(ej: Ejemplo): Mensaje[] {
  const [primera, segunda] = ej.etapas;
  return [
    { de: "negocio", hora: "10:02", texto: `Hola Andrea, ya quedó tu pedido: ${ej.pedido.toLowerCase()}. Aquí ves cómo va y pagas cada etapa con CoDi desde tu banco:`, enlace: ej.folio },
    { de: "cliente", hora: "10:05", texto: `Va, ya pagué el ${primera.nombre.toLowerCase()} desde mi app del banco` },
    { de: "negocio", hora: "10:05", texto: `Me llegó al momento, gracias. Ya está: ${primera.al_pagar.toLowerCase()}.` },
    { de: "nota", hora: "", texto: "Unos días después" },
    { de: "negocio", hora: "17:40", texto: `Ya toca ${segunda.nombre.toLowerCase()} (${pesos(segunda.monto).replace(".00", "")}). En el mismo enlace lo pagas cuando quieras.` },
    { de: "cliente", hora: "17:46", texto: "Listo, pagado. ¡Gracias!" },
  ];
}

// Chat de ejemplo: se escribe solo cuando entra en pantalla; con movimiento reducido se muestra completo
function ChatEjemplo({ ej }: { ej: Ejemplo }) {
  const mensajes = useMemo(() => mensajesDe(ej), [ej]);
  const caja = useRef<HTMLDivElement>(null);
  const lista = useRef<HTMLDivElement>(null);
  const reducido = typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const [visibles, setVisibles] = useState(reducido ? mensajes.length : 0);
  const [escribiendo, setEscribiendo] = useState(false);
  const [activo, setActivo] = useState(false);

  useEffect(() => {
    const el = caja.current;
    if (!el || reducido) return;
    const obs = new IntersectionObserver(([e]) => { if (e.isIntersecting) { setActivo(true); obs.disconnect(); } }, { threshold: 0.35 });
    obs.observe(el);
    return () => obs.disconnect();
  }, [reducido]);

  useEffect(() => {
    if (!activo || visibles >= mensajes.length) return;
    const siguiente = mensajes[visibles];
    const pausa = siguiente.de === "nota" ? 500 : 650;
    setEscribiendo(siguiente.de !== "nota");
    const t = setTimeout(() => { setEscribiendo(false); setVisibles((v) => v + 1); }, pausa + Math.min(siguiente.texto.length * 12, 900));
    return () => clearTimeout(t);
  }, [activo, visibles, mensajes]);

  useEffect(() => {
    const l = lista.current;
    if (l) l.scrollTo({ top: l.scrollHeight, behavior: reducido ? "auto" : "smooth" });
  }, [visibles, escribiendo, reducido]);

  const quien = visibles < mensajes.length ? mensajes[visibles].de : null;
  return (
    <section className="chat-seccion" aria-labelledby="chat-titulo">
      <div className="chat-texto">
        <h2 id="chat-titulo">Así le llega a tu cliente</h2>
        <p>
          Desde tu panel mandas el enlace del pedido por WhatsApp. Tu cliente paga cada etapa en la app de su banco y tú
          lo ves al instante, sin perseguir transferencias ni pedir capturas.
        </p>
        <ol className="chat-pasos">
          <li>Creas el pedido y eliges las etapas.</li>
          <li>Le mandas el enlace con un toque.</li>
          <li>Cada pago se confirma solo y el pedido avanza.</li>
        </ol>
      </div>
      <div className="telefono" ref={caja}>
        <div className="telefono-cabeza">
          <span className="telefono-avatar" aria-hidden="true">A</span>
          <span><strong>Andrea</strong><small>{escribiendo && quien === "cliente" ? "escribiendo…" : "en línea"}</small></span>
        </div>
        <div className="telefono-chat" ref={lista} aria-live="polite">
          {mensajes.slice(0, visibles).map((m, i) => m.de === "nota" ? (
            <p key={i} className="burbuja-nota">{m.texto}</p>
          ) : (
            <div key={i} className={`burbuja ${m.de}`}>
              <p>{m.texto}</p>
              {m.enlace && (
                <span className="burbuja-enlace">
                  <strong>Pedido {m.enlace}</strong>
                  <small>Ve el avance y paga con CoDi</small>
                </span>
              )}
              <time>{m.hora}{m.de === "negocio" && <span className="leido" aria-hidden="true"> ✓✓</span>}</time>
            </div>
          ))}
          {escribiendo && quien && quien !== "nota" && (
            <div className={`burbuja escribiendo ${quien}`} aria-label="Escribiendo">
              <span /><span /><span />
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
