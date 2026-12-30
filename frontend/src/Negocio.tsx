import { useCallback, useEffect, useRef, useState } from "react";
import {
  almacen, api, fechaCorta, pesos, type Config, type CuentaNegocio, type PagoAdmin, type Pedido, type ResumenPedido,
} from "./api";
import Devolver from "./Devolver";
import { NOMBRES_GIROS } from "./Inicio";

const CLAVE = "trama_negocio";
type Vista = "metricas" | "pedidos" | "nuevo" | "pagos" | "cuenta" | number;

export default function Negocio({ config }: { config: Config }) {
  const [token, setToken] = useState(almacen.leer(CLAVE) ?? "");
  const [cuenta, setCuenta] = useState<CuentaNegocio | null>(null);
  const [vista, setVista] = useState<Vista>("metricas");

  const abrir = useCallback(async (t: string, primera: Vista = "metricas") => {
    const c = await api.neg.get<CuentaNegocio>("cuenta", t);
    almacen.guardar(CLAVE, t);
    setToken(t);
    setCuenta(c);
    setVista(primera);
  }, []);

  useEffect(() => {
    if (token) abrir(token).catch(() => almacen.guardar(CLAVE, null));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  if (!cuenta) return <Acceso config={config} abrir={abrir} />;

  const salir = () => {
    api.neg.post("salir", token).catch(() => { /* la sesión vence sola en 12 horas */ });
    almacen.guardar(CLAVE, null); setCuenta(null);
    setToken("");
  };
  const pestanas: [Vista, string][] = [
    ["metricas", "Resumen"], ["pedidos", "Pedidos"], ["nuevo", "+ Nuevo pedido"], ["pagos", "Pagos"], ["cuenta", "Cuenta"],
  ];
  return (
    <div className="panel">
      <div className="encabezado-panel">
        <h1>{cuenta.nombre}</h1>
        <nav className="pestanas">
          {pestanas.map(([k, t]) => (
            <button key={String(k)} className={vista === k ? "activo" : ""} onClick={() => setVista(k)}>{t}</button>
          ))}
          <button className="enlace" onClick={salir}>Salir</button>
        </nav>
      </div>
      {!cuenta.webhook_listo && vista !== "cuenta" && (
        <div className="aviso-pendiente" role="status">
          <span>Falta conectar tu webhook de pey para que los pagos se confirmen solos.</span>
          <button className="enlace" onClick={() => setVista("cuenta")}>Conectarlo</button>
        </div>
      )}
      <div key={String(vista)} className="entrada-suave">
      {vista === "metricas" && <Metricas token={token} />}
      {vista === "pedidos" && <Lista token={token} abrir={(id) => setVista(id)} />}
      {vista === "nuevo" && <NuevoPedido token={token} config={config} creado={(id) => setVista(id)} />}
      {vista === "pagos" && <><SinAsignar token={token} /><Pagos token={token} /></>}
      {vista === "cuenta" && <Cuenta token={token} cuenta={cuenta} cambio={(t = token) => abrir(t, "cuenta")} />}
      {typeof vista === "number" && <Detalle token={token} id={vista} volver={() => setVista("pedidos")} />}
      </div>
    </div>
  );
}

function Acceso({ config, abrir }: { config: Config; abrir: (t: string, primera?: Vista) => Promise<void> }) {
  const [modo, setModo] = useState<"entrar" | "registro">("entrar");
  const [correo, setCorreo] = useState("");
  const [clave, setClave] = useState("");
  const [nombre, setNombre] = useState("");
  const [giro, setGiro] = useState("");
  const [llave, setLlave] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);

  const enviar = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setEnviando(true);
    try {
      if (modo === "registro") {
        const r = await api.registro({ nombre, giro, correo, clave, pey_api_key: llave });
        await abrir(r.token, "cuenta");
      } else {
        const r = await api.entrar(correo, clave); // sin correo entra el negocio principal
        await abrir(r.token);
      }
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setEnviando(false);
    }
  };

  return (
    <section className="tarjeta panel-login entrada">
      <div className="selector acceso-selector" role="tablist">
        <button type="button" role="tab" aria-selected={modo === "entrar"} className={modo === "entrar" ? "activo" : ""}
          onClick={() => { setModo("entrar"); setError(null); }}>Entrar</button>
        <button type="button" role="tab" aria-selected={modo === "registro"} className={modo === "registro" ? "activo" : ""}
          onClick={() => { setModo("registro"); setError(null); }}>Registrar mi negocio</button>
      </div>
      <h1>{modo === "entrar" ? "Entra a tu panel" : "Cobra tus pedidos por etapas"}</h1>
      <p className="gris">
        {modo === "entrar"
          ? "Ve tus pedidos, lo que ya cobraste y descarga todo en Excel."
          : "Crea tu cuenta en un minuto. Los pagos llegan directo a tu cuenta de pey."}
      </p>
      <form onSubmit={enviar}>
        {modo === "registro" && (
          <>
            <label className="campo">Nombre del negocio
              <input value={nombre} onChange={(e) => setNombre(e.target.value)} required maxLength={120} autoComplete="organization" />
            </label>
            <label className="campo">¿Qué vendes?
              <input value={giro} onChange={(e) => setGiro(e.target.value)} list="giros" maxLength={60} placeholder="Muebles, eventos, fotografía…" />
              <datalist id="giros">{NOMBRES_GIROS.map((g) => <option key={g} value={g} />)}</datalist>
            </label>
          </>
        )}
        <label className="campo">Correo
          <input type="email" value={correo} onChange={(e) => setCorreo(e.target.value)} required={modo === "registro"}
            autoComplete="email" maxLength={254} />
        </label>
        <label className="campo">Contraseña
          <input type="password" value={clave} onChange={(e) => setClave(e.target.value)} required minLength={modo === "registro" ? 8 : undefined}
            autoComplete={modo === "registro" ? "new-password" : "current-password"} />
        </label>
        {modo === "registro" && (
          <label className="campo">API key de pey{config.simulado ? " (opcional en modo simulado)" : ""}
            <input type="password" value={llave} onChange={(e) => setLlave(e.target.value)} required={!config.simulado}
              autoComplete="off" spellCheck={false} />
            <span className="letra-chica">
              Créala en <a href="https://portal.pey.mx" target="_blank" rel="noreferrer">portal.pey.mx</a>, en Desarrollador,
              ligada a tu cuenta CoDi. Se guarda cifrada y nadie la puede ver después.
            </span>
          </label>
        )}
        <button className="boton-principal" type="submit" disabled={enviando}>
          {enviando ? "Un momento…" : modo === "entrar" ? "Entrar" : "Crear mi cuenta"}
        </button>
      </form>
      {modo === "entrar" && (
        <p className="letra-chica">¿Eres {config.negocio}? Deja el correo vacío y usa la contraseña del taller.</p>
      )}
      {error && <p className="texto-error" role="alert">{error}</p>}
    </section>
  );
}

function Cuenta({ token, cuenta, cambio }: { token: string; cuenta: CuentaNegocio; cambio: (token?: string) => Promise<void> }) {
  const [secreto, setSecreto] = useState("");
  const [mensaje, setMensaje] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [copiado, setCopiado] = useState(false);
  const url = `${window.location.origin}${cuenta.webhook_ruta}`;

  const copiar = async () => {
    try {
      await navigator.clipboard.writeText(url);
      setCopiado(true);
      setTimeout(() => setCopiado(false), 1500);
    } catch {
      /* el usuario puede copiarla a mano */
    }
  };
  const guardar = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await api.neg.post("cuenta/webhook", token, { secreto });
      setSecreto("");
      setMensaje("Listo: tu webhook quedó conectado.");
      cambio();
    } catch (err) {
      setError((err as Error).message);
    }
  };

  return (
    <div className="rejilla-2">
      <section className="tarjeta">
        <h2>Tu negocio</h2>
        <dl className="datos-cuenta">
          <dt>Nombre</dt><dd>{cuenta.nombre}</dd>
          {cuenta.giro && <><dt>Vende</dt><dd>{cuenta.giro}</dd></>}
          {cuenta.correo && <><dt>Correo</dt><dd>{cuenta.correo}</dd></>}
          {cuenta.rfc && <><dt>RFC</dt><dd>{cuenta.rfc}</dd></>}
          <dt>Llave de pey</dt><dd>{cuenta.llave_lista ? "Guardada (cifrada)" : "Sin llave: no puedes cobrar todavía"}</dd>
          <dt>Webhook</dt><dd>{cuenta.webhook_listo ? "Conectado" : "Pendiente"}</dd>
        </dl>
        {!cuenta.principal && <Rfc token={token} actual={cuenta.rfc} cambio={() => cambio()} />}
      </section>
      <section className="tarjeta">
        <h2>Conecta tu webhook</h2>
        {cuenta.principal ? (
          <p className="gris">El webhook del negocio principal se configura en las variables de entorno del servidor.</p>
        ) : (
          <>
            <ol className="pasos-webhook">
              <li>En portal.pey.mx abre el engrane de tu API key y elige “Crear Webhook”.</li>
              <li>
                Pega esta URL:
                <span className="url-webhook"><code>{url}</code>
                  <button type="button" className="enlace" onClick={copiar}>{copiado ? "Copiada" : "Copiar"}</button>
                </span>
              </li>
              <li>Copia el secreto que te muestra pey (empieza con whsec_) y pégalo aquí.</li>
            </ol>
            <form onSubmit={guardar} className="fila-formulario">
              <label className="campo">Secreto del webhook
                <input type="password" value={secreto} onChange={(e) => setSecreto(e.target.value)} required autoComplete="off" spellCheck={false} />
              </label>
              <button className="boton-principal" type="submit">Guardar</button>
            </form>
            {mensaje && <p className="texto-aviso" role="status">{mensaje}</p>}
            {error && <p className="texto-error" role="alert">{error}</p>}
          </>
        )}
      </section>
      {!cuenta.principal && (
        <>
          <CambioProtegido titulo="Cambia tu llave de pey" etiqueta="Nueva API key de pey" boton="Cambiar llave"
            listo="Listo. Ahora crea el webhook de la llave nueva y pega su secreto."
            guardar={async (clave_actual, pey_api_key) => {
              await api.neg.put("cuenta/llave", token, { clave_actual, pey_api_key });
              await cambio();
            }}>
            Hazlo antes de borrar la llave anterior en pey, para registrar los pagos que falten. Los cobros abiertos
            se cancelan y tus clientes tendrán que generar otro.
          </CambioProtegido>
          <CambioProtegido titulo="Cambia tu contraseña" etiqueta="Nueva contraseña" boton="Cambiar contraseña" minimo={8}
            listo="Listo. Se cerraron las demás sesiones."
            guardar={async (clave_actual, clave_nueva) => {
              const r = await api.neg.put<{ token: string }>("cuenta/clave", token, { clave_actual, clave_nueva });
              await cambio(r.token);
            }}>
            Se cierran todas las sesiones abiertas, menos esta.
          </CambioProtegido>
        </>
      )}
      <Actividad token={token} />
    </div>
  );
}

function Rfc({ token, actual, cambio }: { token: string; actual: string; cambio: () => Promise<void> }) {
  const [rfc, setRfc] = useState(actual);
  const [error, setError] = useState<string | null>(null);
  return (
    <form onSubmit={async (e) => {
      e.preventDefault();
      setError(null);
      try {
        await api.neg.put("cuenta/rfc", token, { rfc });
        await cambio();
      } catch (err) {
        setError((err as Error).message);
      }
    }}>
      <div className="fila-formulario">
        <label className="campo">RFC con el que facturas
          <input value={rfc} onChange={(e) => setRfc(e.target.value.toUpperCase())} required maxLength={13} autoComplete="off" spellCheck={false} />
        </label>
        <button className="boton-secundario" disabled={rfc === actual}>Guardar RFC</button>
      </div>
      <p className="letra-chica">Sirve para comprobar que las facturas que subes son tuyas.</p>
      {error && <p className="texto-error" role="alert">{error}</p>}
    </form>
  );
}

function CambioProtegido({ titulo, etiqueta, boton, listo, minimo, guardar, children }: {
  titulo: string; etiqueta: string; boton: string; listo: string; minimo?: number;
  guardar: (claveActual: string, nuevo: string) => Promise<void>; children: React.ReactNode;
}) {
  const [actual, setActual] = useState("");
  const [nuevo, setNuevo] = useState("");
  const [mensaje, setMensaje] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);
  const enviar = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setMensaje(null);
    setEnviando(true);
    try {
      await guardar(actual, nuevo);
      setActual("");
      setNuevo("");
      setMensaje(listo);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setEnviando(false);
    }
  };
  return (
    <section className="tarjeta">
      <h2>{titulo}</h2>
      <p className="letra-chica">{children}</p>
      <form onSubmit={enviar}>
        <label className="campo">Contraseña actual
          <input type="password" value={actual} onChange={(e) => setActual(e.target.value)} required autoComplete="current-password" />
        </label>
        <label className="campo">{etiqueta}
          <input type="password" value={nuevo} onChange={(e) => setNuevo(e.target.value)} required minLength={minimo}
            autoComplete={minimo ? "new-password" : "off"} spellCheck={false} />
        </label>
        <button className="boton-secundario" type="submit" disabled={enviando}>{enviando ? "Un momento…" : boton}</button>
      </form>
      {mensaje && <p className="texto-aviso" role="status">{mensaje}</p>}
      {error && <p className="texto-error" role="alert">{error}</p>}
    </section>
  );
}

function Actividad({ token }: { token: string }) {
  const [filas, setFilas] = useState<{ id: number; fecha: string; accion: string; objeto: string }[]>([]);
  useEffect(() => {
    api.neg.get<typeof filas>("actividad", token).then(setFilas).catch(() => { /* es solo informativa */ });
  }, [token]);
  if (filas.length === 0) return null;
  return (
    <section className="tarjeta">
      <h2>Actividad reciente</h2>
      <ul className="historial">
        {filas.map((a) => (
          <li key={a.id}><span className="historial-fecha">{fechaCorta(a.fecha)}</span><span>{a.accion}{a.objeto && ` · ${a.objeto}`}</span></li>
        ))}
      </ul>
    </section>
  );
}

function Lista({ token, abrir }: { token: string; abrir: (id: number) => void }) {
  const [pedidos, setPedidos] = useState<ResumenPedido[] | null>(null);
  useEffect(() => {
    api.neg.get<ResumenPedido[]>("pedidos", token).then(setPedidos);
  }, [token]);
  if (!pedidos) return <p className="cargando">Cargando…</p>;
  return (
    <section className="tarjeta">
      <div className="fila-resumen">
        <h2>Pedidos</h2>
        <button className="enlace" onClick={() => api.neg.descargar("exportar.xlsx", token, "trama.xlsx")}>Exportar a Excel</button>
      </div>
      {pedidos.length === 0 ? (
        <p className="gris">Todavía no hay pedidos. Crea el primero en “+ Nuevo pedido”.</p>
      ) : (
        <table className="tabla clicable">
          <thead><tr><th>Folio</th><th>Cliente</th><th>Total</th><th>Cobrado</th><th>Estado</th></tr></thead>
          <tbody>
            {pedidos.map((p) => (
              <tr key={p.id} onClick={() => abrir(p.id)} tabIndex={0} onKeyDown={(e) => e.key === "Enter" && abrir(p.id)}>
                <td><strong>{p.folio}</strong>{p.demo && <span className="etiqueta"> demo</span>}</td>
                <td>{p.cliente}<span className="gris"> · {p.descripcion}</span></td>
                <td>{pesos(p.total)}</td>
                <td>{pesos(p.cobrado)}</td>
                <td><span className={`etiqueta ${p.liquidado ? "pagado" : "pendiente"}`}>{p.estado}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

type EtapaForm = { nombre: string; pct: string; al_pagar: string };
const PLANTILLAS: Record<string, EtapaForm[]> = {
  "30 / 40 / 30": [
    { nombre: "Anticipo", pct: "30", al_pagar: "En producción" },
    { nombre: "Avance", pct: "40", al_pagar: "Listo para entregar" },
    { nombre: "Liquidación", pct: "30", al_pagar: "Entregado" },
  ],
  "50 / 50": [
    { nombre: "Anticipo", pct: "50", al_pagar: "En proceso" },
    { nombre: "Liquidación", pct: "50", al_pagar: "Entregado" },
  ],
  "Pago único": [{ nombre: "Pago", pct: "100", al_pagar: "Pagado" }],
};

function repartir(total: number, etapas: EtapaForm[]): number[] {
  // Montos en centavos; la última etapa absorbe el redondeo para que sumen exacto
  const cent = Math.round(total * 100);
  const montos = etapas.map((e) => Math.floor((cent * Number(e.pct || 0)) / 100));
  if (montos.length) montos[montos.length - 1] = cent - montos.slice(0, -1).reduce((a, b) => a + b, 0);
  return montos.map((m) => m / 100);
}

function NuevoPedido({ token, config, creado }: { token: string; config: Config; creado: (id: number) => void }) {
  const [cliente, setCliente] = useState("");
  const [descripcion, setDescripcion] = useState("");
  const [total, setTotal] = useState("");
  const [etapas, setEtapas] = useState<EtapaForm[]>(PLANTILLAS["30 / 40 / 30"]);
  const [error, setError] = useState<string | null>(null);
  const [guardando, setGuardando] = useState(false);

  const totalNum = Number(total.replace(/,/g, "")) || 0;
  const suma = etapas.reduce((s, e) => s + Number(e.pct || 0), 0);
  const montos = repartir(totalNum, etapas);
  const limite = Number(config.limite_cobro);

  const cambiar = (i: number, campo: keyof EtapaForm, valor: string) =>
    setEtapas((es) => es.map((e, j) => (j === i ? { ...e, [campo]: valor } : e)));

  const guardar = async (ev: React.FormEvent) => {
    ev.preventDefault();
    setError(null);
    if (suma !== 100) return setError(`Los porcentajes suman ${suma}%, deben sumar 100%`);
    setGuardando(true);
    try {
      const p = await api.neg.post<Pedido>("pedidos", token, {
        cliente, descripcion, total: totalNum.toFixed(2),
        etapas: etapas.map((e, i) => ({ nombre: e.nombre, al_pagar: e.al_pagar, monto: montos[i].toFixed(2) })),
      });
      creado(p.id!);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setGuardando(false);
    }
  };

  return (
    <form className="tarjeta formulario" onSubmit={guardar}>
      <h2>Nuevo pedido</h2>
      <div className="rejilla-2">
        <label className="campo">Cliente<input value={cliente} onChange={(e) => setCliente(e.target.value)} required maxLength={120} /></label>
        <label className="campo">Total (MXN)<input inputMode="decimal" value={total} onChange={(e) => setTotal(e.target.value.replace(/[^\d.,]/g, ""))} required placeholder="12000" /></label>
      </div>
      <label className="campo ancho">Descripción<input value={descripcion} onChange={(e) => setDescripcion(e.target.value)} required maxLength={300} placeholder="Mesa de comedor de nogal 1.80 m" /></label>

      <div className="fila-resumen">
        <h3>Etapas de pago</h3>
        <div className="plantillas">
          {Object.keys(PLANTILLAS).map((k) => (
            <button type="button" key={k} className="chip" onClick={() => setEtapas(PLANTILLAS[k])}>{k}</button>
          ))}
        </div>
      </div>
      <table className="tabla etapas-form">
        <thead><tr><th>Etapa</th><th>%</th><th>Monto</th><th>Al pagar, el cliente ve…</th><th /></tr></thead>
        <tbody>
          {etapas.map((e, i) => (
            <tr key={i}>
              <td><input value={e.nombre} onChange={(ev) => cambiar(i, "nombre", ev.target.value)} required maxLength={80} aria-label="Nombre de la etapa" /></td>
              <td><input className="corto" inputMode="numeric" value={e.pct} onChange={(ev) => cambiar(i, "pct", ev.target.value.replace(/\D/g, ""))} aria-label="Porcentaje" /></td>
              <td className="mono">
                {pesos(montos[i] || 0)}
                {montos[i] > limite && <span className="aviso-chico" title="Se cobrará en varias partes"> · en partes</span>}
              </td>
              <td><input value={e.al_pagar} onChange={(ev) => cambiar(i, "al_pagar", ev.target.value)} maxLength={80} aria-label="Estado al pagar" /></td>
              <td>{etapas.length > 1 && <button type="button" className="enlace" onClick={() => setEtapas((es) => es.filter((_, j) => j !== i))}>quitar</button>}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="fila-resumen">
        {etapas.length < 6
          ? <button type="button" className="enlace" onClick={() => setEtapas((es) => [...es, { nombre: "", pct: "0", al_pagar: "" }])}>+ Agregar etapa</button>
          : <span />}
        <span className={suma === 100 ? "gris" : "texto-error"}>Suma: {suma}%</span>
      </div>
      <button className="boton-principal" disabled={guardando}>{guardando ? "Creando…" : "Crear pedido"}</button>
      {error && <p className="texto-error" role="alert">{error}</p>}
    </form>
  );
}

function Detalle({ token, id, volver }: { token: string; id: number; volver: () => void }) {
  const [p, setP] = useState<Pedido | null>(null);
  const [nota, setNota] = useState("");
  const [avanceTexto, setAvanceTexto] = useState("");
  const [mensaje, setMensaje] = useState<string | null>(null);
  const [avisos, setAvisos] = useState<string[]>([]);
  const archivo = useRef<HTMLInputElement>(null);

  const cargar = useCallback(() => api.neg.get<Pedido>(`pedidos/${id}`, token).then(setP), [id, token]);
  useEffect(() => {
    cargar();
    const t = setInterval(cargar, 5000);
    return () => clearInterval(t);
  }, [cargar]);

  if (!p) return <p className="cargando">Cargando…</p>;
  const enlace = `${window.location.origin}/#/p/${p.token}`;
  const siguiente = p.etapas.find((e) => e.estado === "pendiente");
  const hayPorCobrar = p.etapas.some((e) => e.estado === "por_cobrar");

  const accion = async (f: () => Promise<Pedido | { pedido: Pedido; avisos: string[] }>) => {
    setMensaje(null);
    try {
      const r = await f();
      if ("pedido" in r) {
        setP(r.pedido);
        setAvisos(r.avisos);
      } else setP(r);
    } catch (e) {
      setMensaje((e as Error).message);
    }
  };

  return (
    <div>
      <button className="enlace volver" onClick={volver}>
        <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true" style={{ verticalAlign: "-2px", marginRight: 4 }}>
          <path d="M10 3L5 8l5 5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        Pedidos
      </button>
      <section className="tarjeta">
        <div className="fila-resumen">
          <div>
            <h2>{p.cliente} · {p.descripcion}</h2>
            <p className="meta">Pedido {p.folio}{p.demo ? " · demo" : ""}</p>
            <strong className="estado-pedido">{p.estado}</strong>
          </div>
          <div className="derecha">
            <span className="etiqueta-chica">Cobrado</span>
            <strong>{pesos(p.cobrado)} <span className="gris">de {pesos(p.total)}</span></strong>
          </div>
        </div>
        <div className="enlace-cliente">
          <input readOnly value={enlace} aria-label="Enlace para el cliente" onFocus={(e) => e.target.select()} />
          <button className="boton-secundario" onClick={() => { navigator.clipboard?.writeText(enlace); setMensaje("Enlace copiado"); }}>Copiar enlace</button>
          <a className="boton-secundario boton-whatsapp" href={`https://wa.me/?text=${encodeURIComponent(
            `Hola ${p.cliente.split(" ")[0]}, aquí puedes ver tu pedido ${p.folio} de ${p.negocio} y pagar cada etapa con CoDi desde tu banco: ${enlace}`,
          )}`} target="_blank" rel="noreferrer">Mandar por WhatsApp</a>
          <a className="boton-secundario" href={`#/p/${p.token}`} target="_blank" rel="noreferrer">Ver como cliente</a>
        </div>
        <button className="enlace" onClick={() => {
          if (window.confirm("El enlace actual dejará de funcionar y tendrás que mandar el nuevo. ¿Generar otro?")) {
            accion(() => api.neg.post<Pedido>(`pedidos/${p.id}/enlace`, token)).then(() => setMensaje((m) => m ?? "Enlace nuevo listo: mándaselo a tu cliente"));
          }
        }}>Generar un enlace nuevo</button>
      </section>

      <section className="tarjeta">
        <h2>Etapas</h2>
        <table className="tabla">
          <thead><tr><th>#</th><th>Etapa</th><th>Monto</th><th>Pagado</th><th>Estado</th></tr></thead>
          <tbody>
            {p.etapas.map((e) => (
              <tr key={e.orden}>
                <td>{e.orden}</td><td>{e.nombre}</td><td>{pesos(e.monto)}</td><td>{pesos(e.pagado)}</td>
                <td><span className={`etiqueta ${e.estado === "pagada" ? "pagado" : e.estado === "por_cobrar" ? "pendiente" : ""}`}>
                  {e.estado === "pagada" ? "pagada" : e.estado === "por_cobrar" ? (e.cobro?.estado === "pendiente" ? "esperando pago" : "por cobrar") : "pendiente"}
                </span></td>
              </tr>
            ))}
          </tbody>
        </table>
        {siguiente && !hayPorCobrar && !p.cancelado && (
          <div className="habilitar">
            <label className="campo ancho">
              Nota para el cliente (opcional)
              <input value={nota} onChange={(e) => setNota(e.target.value)} maxLength={300} placeholder="Ya terminamos el armado; falta el acabado." />
            </label>
            <button className="boton-principal" onClick={() => accion(async () => {
              const r = await api.neg.post<Pedido>(`pedidos/${p.id}/etapas/${siguiente.orden}/habilitar`, token, { texto: nota });
              setNota("");
              return r;
            })}>
              Solicitar pago de “{siguiente.nombre}” ({pesos(siguiente.restante)})
            </button>
          </div>
        )}
      </section>

      <section className="tarjeta">
        <h2>Factura y complementos de pago</h2>
        {p.factura ? (
          <p>
            Factura <span className="mono">{p.factura.uuid}</span> · {p.factura.metodo_pago} · {pesos(p.factura.total)}
            {" · "}{p.factura.receptor_rfc}
          </p>
        ) : (
          <p className="gris">Sube el XML de la factura del pedido (PPD) y calculamos los datos de cada complemento de pago.</p>
        )}
        <input ref={archivo} type="file" accept=".xml" hidden onChange={(e) => {
          const f = e.target.files?.[0];
          e.target.value = "";
          if (f) accion(() => api.neg.subir<{ pedido: Pedido; avisos: string[] }>(`pedidos/${p.id}/factura`, token, f));
        }} />
        <button className="boton-secundario" onClick={() => archivo.current?.click()}>{p.factura ? "Cambiar factura" : "Subir XML de la factura"}</button>
        {[...avisos, ...(p.avisos_factura ?? [])].length > 0 && (
          <ul className="avisos">{[...avisos, ...(p.avisos_factura ?? [])].map((a) => <li key={a}>{a}</li>)}</ul>
        )}
        {p.complementos && p.complementos.length > 0 && (
          <>
            <table className="tabla">
              <thead><tr><th>Parcialidad</th><th>Fecha de pago</th><th>Forma</th><th>Saldo anterior</th><th>Pagado</th><th>Saldo insoluto</th></tr></thead>
              <tbody>
                {p.complementos.map((c) => (
                  <tr key={c.num_parcialidad}>
                    <td>{c.num_parcialidad} · {c.etapa}</td><td>{c.fecha_pago.replace("T", " ")}</td><td>{c.forma_pago}</td>
                    <td>{pesos(c.saldo_anterior)}</td><td>{pesos(c.importe_pagado)}</td><td>{pesos(c.saldo_insoluto)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="letra-chica">
              Datos para emitir cada complemento de pago (REP) con tu sistema de facturación. Trama no timbra CFDI;
              confirma la forma de pago con tu contador.
            </p>
          </>
        )}
      </section>

      <section className="tarjeta">
        <h2>Historial</h2>
        <form className="nota-form" onSubmit={(e) => { e.preventDefault(); accion(async () => { const r = await api.neg.post<Pedido>(`pedidos/${p.id}/notas`, token, { texto: avanceTexto }); setAvanceTexto(""); return r; }); }}>
          <input value={avanceTexto} onChange={(e) => setAvanceTexto(e.target.value)} placeholder="Escribe un avance para el cliente" maxLength={500} aria-label="Avance para el cliente" />
          <button className="boton-secundario" disabled={!avanceTexto.trim()}>Publicar</button>
        </form>
        <ul className="historial">
          {p.avances.map((a, i) => <li key={i} className={`av-${a.tipo}`}><span className="historial-fecha">{fechaCorta(a.fecha)}</span><span>{a.texto}</span></li>)}
        </ul>
        {!p.cancelado && (Number(p.cobrado) === 0 ? (
          <button className="enlace peligro" onClick={() => {
            const factura = p.factura ? "\n\nTiene factura: pregunta a tu contador si hay que cancelarla o emitir una nota de crédito." : "";
            if (window.confirm(`¿Cancelar el pedido ${p.folio} de ${p.cliente}? No se puede deshacer.${factura}`)) {
              accion(() => api.neg.post<Pedido>(`pedidos/${p.id}/cancelar`, token));
            }
          }}>Cancelar pedido</button>
        ) : (
          <p className="letra-chica">Para cancelar este pedido, primero registra en Pagos la devolución de lo cobrado.</p>
        ))}
      </section>
      {mensaje && <p className="texto-aviso" role="status">{mensaje}</p>}
    </div>
  );
}

interface Metricas {
  pedidos: number; pedidos_demo: number; liquidados: number;
  vendido_mxn: string; cobrado_mxn: string; por_cobrar_mxn: string; recibido_codi_mxn: string;
  cobros: { generados: number; pagados: number; expirados: number; qr: number; push: number };
  conversion_cobro_a_pago: number | null; mediana_seg_qr_a_pago: number | null; mediana_seg_etapa_a_pago: number | null;
  comision_tarjeta_evitada_est_mxn: string; supuesto_tarjeta: string;
  pagos_por_hora: number[]; pagos_por_dia: { dia: string; pagos: number }[]; devoluciones_pendientes: number;
}

const duracion = (s: number | null) => s === null ? "—" : s < 120 ? `${Math.round(s)} s` : s < 7200 ? `${Math.round(s / 60)} min` : `${(s / 3600).toFixed(1)} h`;

function Metricas({ token }: { token: string }) {
  const [m, setM] = useState<Metricas | null>(null);
  useEffect(() => {
    const cargar = () => api.neg.get<Metricas>("metricas", token).then(setM);
    cargar();
    const t = setInterval(cargar, 10000);
    return () => clearInterval(t);
  }, [token]);
  if (!m) return <p className="cargando">Cargando…</p>;
  const maxH = Math.max(1, ...m.pagos_por_hora);
  const maxD = Math.max(1, ...m.pagos_por_dia.map((d) => d.pagos));
  return (
    <>
      <div className="fila-resumen resumen-encabezado">
        <h2>Resumen</h2>
        <button className="boton-secundario" onClick={() => api.neg.descargar("exportar.xlsx", token, "trama.xlsx")}>Descargar Excel</button>
      </div>
      <div className="kpis">
        <div className="kpi"><span className="kpi-valor">{pesos(m.cobrado_mxn)}</span><span className="kpi-etiqueta">cobrado de {pesos(m.vendido_mxn)} vendido</span></div>
        <div className="kpi"><span className="kpi-valor">{pesos(m.por_cobrar_mxn)}</span><span className="kpi-etiqueta">por cobrar</span></div>
        <div className="kpi"><span className="kpi-valor">{duracion(m.mediana_seg_etapa_a_pago)}</span><span className="kpi-etiqueta">mediana de “toca pagar” a pagado</span></div>
        <div className="kpi"><span className="kpi-valor">{duracion(m.mediana_seg_qr_a_pago)}</span><span className="kpi-etiqueta">mediana de QR a pago</span></div>
      </div>
      <div className="rejilla-2">
        <section className="tarjeta">
          <h2>Cobros</h2>
          <p>{m.cobros.pagados} pagados de {m.cobros.generados} generados · {m.cobros.expirados} vencidos ·
            conversión {m.conversion_cobro_a_pago === null ? "—" : `${Math.round(m.conversion_cobro_a_pago * 100)}%`}</p>
          <p className="gris">{m.cobros.qr} por QR · {m.cobros.push} al celular · {m.pedidos} pedidos ({m.pedidos_demo} demo) · {m.liquidados} liquidados</p>
          {m.devoluciones_pendientes > 0 && <p className="texto-error">{m.devoluciones_pendientes} pagos por devolver (ver Pagos)</p>}
        </section>
        <section className="tarjeta">
          <h2>Lo que costaría con tarjeta</h2>
          <p className="numero-grande">{pesos(m.comision_tarjeta_evitada_est_mxn)}</p>
          <p className="letra-chica">Comisiones estimadas evitadas con el supuesto {m.supuesto_tarjeta} por cobro. Recibido con CoDi: {pesos(m.recibido_codi_mxn)}.</p>
        </section>
      </div>
      <section className="tarjeta">
        <h2>Pagos por hora (CDMX)</h2>
        <div className="barras" role="img" aria-label="Pagos por hora">
          {m.pagos_por_hora.map((v, h) => (
            <div key={h} className="barra-col" title={`${h}:00 · ${v}`}><div className="barra" style={{ height: `${(v / maxH) * 100}%` }} /><span>{h % 3 === 0 ? h : ""}</span></div>
          ))}
        </div>
      </section>
      <section className="tarjeta">
        <h2>Pagos en los últimos 14 días</h2>
        <div className="barras" role="img" aria-label="Pagos por día">
          {m.pagos_por_dia.map((d) => (
            <div key={d.dia} className="barra-col" title={`${d.dia} · ${d.pagos}`}><div className="barra" style={{ height: `${(d.pagos / maxD) * 100}%` }} /><span>{d.dia.slice(8)}</span></div>
          ))}
        </div>
      </section>
    </>
  );
}

interface PagoSinAsignar {
  id: number; monto: string; moneda: string; concepto: string; pagado: string;
  clabe: string | null; clabe_disponible: boolean; clave_rastreo: string | null;
}

function SinAsignar({ token }: { token: string }) {
  const [pagos, setPagos] = useState<PagoSinAsignar[]>([]);
  const [clabe, setClabe] = useState<Record<number, string>>({});
  const cargar = useCallback(() => api.neg.get<PagoSinAsignar[]>("pagos-sin-asignar", token).then(setPagos), [token]);
  useEffect(() => { cargar(); }, [cargar]);
  if (pagos.length === 0) return null;
  return (
    <section className="tarjeta">
      <h2>Pagos sin pedido</h2>
      <p className="letra-chica">
        Entraron a tu cuenta con tu llave de pey, pero no corresponden a ningún cobro de Trama. Pueden ser de otro
        sistema que use la misma llave. Revísalos y márcalos cuando sepas de qué son.
      </p>
      <table className="tabla">
        <thead><tr><th>Fecha</th><th>Concepto</th><th>Monto</th><th>Rastreo</th><th>CLABE</th><th /></tr></thead>
        <tbody>
          {pagos.map((p) => (
            <tr key={p.id}>
              <td>{p.pagado.replace("T", " ").slice(0, 16)}</td>
              <td>{p.concepto || "—"}</td>
              <td>{p.moneda === "MXN" ? pesos(p.monto) : `${p.monto} ${p.moneda}`}</td>
              <td className="mono">{p.clave_rastreo ?? "—"}</td>
              <td className="mono">{clabe[p.id] ?? p.clabe ?? "—"}</td>
              <td>
                {p.clabe_disponible && !clabe[p.id] && (
                  <button className="enlace" onClick={async () => { const r = await api.neg.post<{ clabe: string }>(`pagos-sin-asignar/${p.id}/clabe`, token); setClabe((c) => ({ ...c, [p.id]: r.clabe })); }}>ver CLABE</button>
                )}
                <button className="enlace" onClick={async () => {
                  if (!window.confirm(`¿Ya sabes de qué es este pago de ${p.monto} ${p.moneda}? Se quita de la lista y se borra su CLABE.`)) return;
                  await api.neg.post(`pagos-sin-asignar/${p.id}/resuelto`, token);
                  cargar();
                }}>marcar revisado</button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function Pagos({ token }: { token: string }) {
  const [pagos, setPagos] = useState<PagoAdmin[]>([]);
  const [devolviendo, setDevolviendo] = useState<PagoAdmin | null>(null);
  const [mensaje, setMensaje] = useState<string | null>(null);
  const cargar = useCallback(() => api.neg.get<PagoAdmin[]>("pagos", token).then(setPagos), [token]);
  useEffect(() => { cargar(); }, [cargar]);
  const deshacer = async (id: number, monto: string) => {
    if (!window.confirm(`¿Anular el registro de la devolución de ${pesos(monto)}? Hazlo solo si no devolviste ese dinero.`)) return;
    try {
      await api.neg.post(`devoluciones/${id}/deshacer`, token);
      setMensaje("Registro anulado");
    } catch (e) {
      setMensaje((e as Error).message);
    }
    cargar();
  };
  return (
    <section className="tarjeta">
      <h2>Pagos recibidos</h2>
      <p className="letra-chica">
        pey no puede revertir un pago CoDi: las devoluciones se hacen por SPEI desde tu banco a la CLABE de quien pagó.
        La CLABE se guarda cifrada y se borra un día después de completar la devolución o a los 30 días del pago.
      </p>
      {mensaje && <p className="texto-aviso" role="status">{mensaje}</p>}
      <table className="tabla">
        <thead><tr><th>Fecha</th><th>Pedido</th><th>Monto</th><th>Devolución</th><th>Rastreo</th><th>CLABE</th><th /></tr></thead>
        <tbody>
          {pagos.map((p) => (
            <tr key={p.id}>
              <td>{p.pagado.replace("T", " ").slice(0, 16)}</td>
              <td>{p.folio} · {p.etapa}</td>
              <td>{pesos(p.monto)}</td>
              <td>
                {Number(p.por_devolver) > 0 && <div className="texto-error" title={p.motivo ?? ""}>Falta devolver {pesos(p.por_devolver)}</div>}
                {p.devoluciones.map((d) => (
                  <div key={d.id}>
                    Devuelto {pesos(d.monto)}{d.clave_rastreo && <> · <span className="mono">{d.clave_rastreo}</span></>}
                    {d.se_puede_deshacer && <>{" "}<button className="enlace" onClick={() => deshacer(d.id, d.monto)}>deshacer</button></>}
                  </div>
                ))}
                {Number(p.por_devolver) === 0 && p.devoluciones.length === 0 && "—"}
              </td>
              <td className="mono">{p.clave_rastreo ?? "—"}</td>
              <td className="mono">{p.clabe ?? "—"}</td>
              <td>{Number(p.devolvible) > 0 && <button className="enlace" onClick={() => { setMensaje(null); setDevolviendo(p); }}>devolver…</button>}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {devolviendo && (
        <Devolver key={devolviendo.id} token={token} pago={devolviendo} cerrar={(registrada) => {
          setDevolviendo(null);
          if (registrada) {
            setMensaje("Devolución registrada. Tienes 24 horas para deshacerla.");
            cargar();
          }
        }} />
      )}
    </section>
  );
}
