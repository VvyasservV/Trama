import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import {
  almacen, alVencerSesion, api, copiar, fechaCorta, pesos, type Config, type CuentaNegocio, type PagoAdmin,
  type Pedido, type ResumenPedido,
} from "./api";
import { EstadoCarga, useCarga } from "./carga";
import { Check } from "./Cliente";
import Devolver from "./Devolver";
import { NOMBRES_GIROS } from "./Inicio";
import Tabla from "./Tabla";

const CLAVE = "trama_negocio";
type Vista = "metricas" | "pedidos" | "nuevo" | "pagos" | "marca" | "cuenta" | number;
// Pesa y solo la usa quien está diseñando
const EditorMarca = lazy(() => import("./marca/Editor"));

const enlaceDe = (v: Vista) => `#/negocio/${typeof v === "number" ? `pedidos/${v}` : v}`;
const irA = (v: Vista) => { window.location.hash = enlaceDe(v); };
function vistaDe(ruta: string): Vista {
  const [, seccion, id] = ruta.split("/");
  if (seccion === "pedidos" && /^\d+$/.test(id ?? "")) return Number(id);
  return seccion === "pedidos" || seccion === "nuevo" || seccion === "pagos" || seccion === "marca" || seccion === "cuenta" ? seccion : "metricas";
}

export default function Negocio({ config, ruta }: { config: Config; ruta: string }) {
  const [token, setToken] = useState(almacen.leer(CLAVE) ?? "");
  const [cuenta, setCuenta] = useState<CuentaNegocio | null>(null);
  const [vencida, setVencida] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const vista = vistaDe(ruta);
  const actual = useRef({ token, cuenta });
  actual.current = { token, cuenta };

  const abrir = useCallback(async (t: string, primera?: Vista) => {
    const c = await api.neg.get<CuentaNegocio>("cuenta", t);
    const antes = actual.current.cuenta;
    almacen.guardar(CLAVE, t);
    setToken(t);
    setCuenta(c);
    setVencida(false);
    if (primera) irA(primera);
    else if (antes && antes.correo !== c.correo) irA("metricas"); // entró otro negocio: lo que se veía no es suyo
  }, []);

  useEffect(() => alVencerSesion((t) => {
    if (t !== actual.current.token) return; // una consulta con la sesión anterior
    almacen.guardar(CLAVE, null);
    setVencida(true);
  }), []);

  const reabrir = useCallback(() => {
    setError(null);
    if (token) abrir(token).catch((e) => setError((e as Error).message));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(reabrir, [reabrir]);

  const registro = ruta === "negocio/registro";
  const acceso = <Acceso key={String(registro)} config={config} abrir={abrir} vencida={vencida} registro={registro} />;
  if (!cuenta) {
    if (!token || vencida) return acceso;
    if (!error) return <p className="cargando">Cargando…</p>;
    return (
      <div className="tarjeta error" role="alert">
        <p>{error}</p>
        <button className="boton-secundario" onClick={reabrir}>Reintentar</button>
      </div>
    );
  }

  const salir = () => {
    api.neg.post("salir", token).catch(() => { /* la sesión vence sola en 12 horas */ });
    almacen.guardar(CLAVE, null);
    setCuenta(null);
    setToken("");
    irA("metricas");
  };
  // En modo simulado se cobra sin cuenta de pey
  const listo = config.simulado || (cuenta.llave_lista && cuenta.webhook_listo);
  const pestanas: [Vista, string][] = [
    ["metricas", "Resumen"], ["pedidos", "Pedidos"], ["pagos", "Pagos"], ["marca", "Diseño"], ["cuenta", "Cuenta"],
  ];
  // Con la sesión vencida el panel se oculta sin desmontarse, para no perder lo que se estaba escribiendo
  return (
    <>
    {vencida && acceso}
    <div className="panel" hidden={vencida} key={cuenta.correo ?? "principal"}>
      <div className="encabezado-panel">
        <h1>{cuenta.nombre}</h1>
        <a className="boton-secundario" href={enlaceDe("nuevo")} aria-current={vista === "nuevo" ? "page" : undefined}>+ Nuevo pedido</a>
        <nav className="pestanas" aria-label="Panel">
          {pestanas.map(([k, t]) => (
            <a key={k} href={enlaceDe(k)} className={vista === k ? "activo" : ""} aria-current={vista === k ? "page" : undefined}>{t}</a>
          ))}
        </nav>
      </div>
      {/* En Resumen lo dicen los primeros pasos, y cada pedido lo dice donde importa */}
      {!listo && (vista === "pedidos" || vista === "pagos") && (
        <div className="aviso-pendiente" role="status">
          <span>{cuenta.llave_lista
            ? "Falta activar los avisos de pey para que los pagos se confirmen al momento."
            : "Tus clientes todavía no pueden pagar: falta conectar tu cuenta de pey."}</span>
          <a className="enlace" href={enlaceDe("cuenta")}>{cuenta.llave_lista ? "Activarlos" : "Conectarla"}</a>
        </div>
      )}
      <div key={String(vista)} className="entrada-suave">
      {vista === "metricas" && <Metricas token={token} cuenta={cuenta} simulado={config.simulado} />}
      {vista === "pedidos" && <Lista token={token} />}
      {vista === "nuevo" && <NuevoPedido token={token} config={config} creado={irA} />}
      {vista === "pagos" && <><SinAsignar token={token} /><Pagos token={token} /></>}
      {vista === "marca" && <Suspense fallback={<p className="cargando">Cargando…</p>}><EditorMarca token={token} negocio={cuenta.nombre} /></Suspense>}
      {vista === "cuenta" && <Cuenta token={token} cuenta={cuenta} simulado={config.simulado} salir={salir} cambio={(t = token) => abrir(t, "cuenta")} />}
      {typeof vista === "number" && <Detalle token={token} id={vista} />}
      </div>
    </div>
    </>
  );
}

function Acceso({ config, abrir, vencida, registro }: {
  config: Config; abrir: (t: string, primera?: Vista) => Promise<void>; vencida: boolean; registro: boolean;
}) {
  const [modo, setModo] = useState<"entrar" | "registro">(registro ? "registro" : "entrar");
  const [correo, setCorreo] = useState("");
  const [clave, setClave] = useState("");
  const [nombre, setNombre] = useState("");
  const [giro, setGiro] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);

  const enviar = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setEnviando(true);
    try {
      if (modo === "registro") {
        const r = await api.registro({ nombre, giro, correo, clave });
        await abrir(r.token, "metricas");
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
      {vencida && <p className="nota" role="status">Tu sesión venció. Entra de nuevo para seguir donde ibas.</p>}
      <div className="selector acceso-selector">
        <button type="button" aria-pressed={modo === "entrar"} className={modo === "entrar" ? "activo" : ""}
          onClick={() => { setModo("entrar"); setError(null); }}>Entrar</button>
        <button type="button" aria-pressed={modo === "registro"} className={modo === "registro" ? "activo" : ""}
          onClick={() => { setModo("registro"); setError(null); }}>Registrar mi negocio</button>
      </div>
      <h1>{modo === "entrar" ? "Entra a tu panel" : "Cobra tus pedidos por etapas"}</h1>
      <p className="gris">
        {modo === "entrar"
          ? "Ve tus pedidos, lo que ya cobraste y descarga todo en Excel."
          : "Crea tu cuenta y arma tu primer pedido. Para cobrar, después conectas tu cuenta de pey."}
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

function Cuenta({ token, cuenta, simulado, salir, cambio }: {
  token: string; cuenta: CuentaNegocio; simulado: boolean; salir: () => void; cambio: (token?: string) => Promise<void>;
}) {
  const [secreto, setSecreto] = useState("");
  const [mensaje, setMensaje] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [copiado, setCopiado] = useState(false);
  const url = `${window.location.origin}${cuenta.webhook_ruta}`;

  const copiarUrl = async () => {
    if (!await copiar(url)) return; // se puede copiar a mano
    setCopiado(true);
    setTimeout(() => setCopiado(false), 1500);
  };
  const guardar = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await api.neg.post("cuenta/webhook", token, { secreto });
      setSecreto("");
      setMensaje("Listo: los avisos de pago quedaron activos.");
      cambio();
    } catch (err) {
      setError((err as Error).message);
    }
  };

  return (
    <div className="rejilla-2">
      {!cuenta.llave_lista && (
        <CambioProtegido titulo="Conecta tu cuenta de pey" etiqueta="API key de pey" boton="Conectar" listo="Listo." principal
          guardar={async (clave_actual, pey_api_key) => {
            await api.neg.put("cuenta/llave", token, { clave_actual, pey_api_key });
            await cambio();
          }}>
          pey genera los cobros CoDi y el dinero llega directo a tu banco. Crea tu API key
          en <a href="https://portal.pey.mx" target="_blank" rel="noreferrer">portal.pey.mx</a>, en Desarrollador, ligada
          a tu cuenta CoDi. Aquí se guarda cifrada y nadie la puede ver después.
        </CambioProtegido>
      )}
      <section className="tarjeta">
        <h2>Tu negocio</h2>
        <dl className="datos-cuenta">
          <dt>Nombre</dt><dd>{cuenta.nombre}</dd>
          {cuenta.giro && <><dt>Vende</dt><dd>{cuenta.giro}</dd></>}
          {cuenta.correo && <><dt>Correo</dt><dd>{cuenta.correo}</dd></>}
          {cuenta.rfc && <><dt>RFC</dt><dd>{cuenta.rfc}</dd></>}
          <dt>Llave de pey</dt><dd>{cuenta.llave_lista ? "Guardada (cifrada)" : "Sin llave: no puedes cobrar todavía"}</dd>
          <dt>Avisos de pago</dt><dd>{cuenta.webhook_listo ? "Activos" : "Pendientes"}</dd>
        </dl>
        {!cuenta.principal && <Rfc token={token} actual={cuenta.rfc} cambio={() => cambio()} />}
        <button className="enlace cerrar-sesion" onClick={salir}>Cerrar sesión</button>
      </section>
      {/* En pey el webhook es de cada llave: sin llave todavía no hay nada que activar */}
      {(cuenta.llave_lista || simulado) && <section className="tarjeta">
        <h2>Activa los avisos de pago</h2>
        {cuenta.principal ? (
          <p className="gris">El webhook del negocio principal se configura en las variables de entorno del servidor.</p>
        ) : (
          <>
            <ol className="pasos-webhook">
              <li>En portal.pey.mx abre el engrane de tu API key y elige “Crear Webhook”.</li>
              <li>
                Pega esta URL:
                <span className="url-webhook"><code>{url}</code>
                  <button type="button" className="enlace" onClick={copiarUrl}>{copiado ? "Copiada" : "Copiar"}</button>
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
      </section>}
      {!cuenta.principal && (
        <>
          {cuenta.llave_lista && <CambioProtegido titulo="Cambia tu llave de pey" etiqueta="Nueva API key de pey" boton="Cambiar llave"
            listo="Listo. Ahora crea el webhook de la llave nueva y pega su secreto."
            guardar={async (clave_actual, pey_api_key) => {
              await api.neg.put("cuenta/llave", token, { clave_actual, pey_api_key });
              await cambio();
            }}>
            Hazlo antes de borrar la llave anterior en pey, para registrar los pagos que falten. Los cobros abiertos
            se cancelan y tus clientes tendrán que generar otro.
          </CambioProtegido>}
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

function CambioProtegido({ titulo, etiqueta, boton, listo, minimo, principal, guardar, children }: {
  titulo: string; etiqueta: string; boton: string; listo: string; minimo?: number; principal?: boolean;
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
        <button className={principal ? "boton-principal" : "boton-secundario"} type="submit" disabled={enviando}>{enviando ? "Un momento…" : boton}</button>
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

function Descargar({ token, clase, texto }: { token: string; clase: string; texto: string }) {
  const [error, setError] = useState<string | null>(null);
  return (
    <span className="derecha">
      <button className={clase} onClick={() => {
        setError(null);
        api.neg.descargar("exportar.xlsx", token, "trama.xlsx").catch((e) => setError((e as Error).message));
      }}>{texto}</button>
      {error && <span className="texto-error" role="alert">{error}</span>}
    </span>
  );
}

const POR_PAGINA = 50; // las que manda el servidor

/** Lista larga por partes. Al recargar vuelve a pedir todas las que ya se veían. */
function usePartes<T extends { id: number }>(vista: string, token: string) {
  const [partes, setPartes] = useState(1);
  const carga = useCarga(useCallback(async () => {
    const filas: T[] = [];
    for (let i = 0; i < partes; i++) {
      const desde = filas.length ? `?antes_de=${filas[filas.length - 1].id}` : "";
      const nuevas = await api.neg.get<T[]>(vista + desde, token);
      filas.push(...nuevas);
      if (nuevas.length < POR_PAGINA) return { filas, hayMas: false };
    }
    return { filas, hayMas: true };
  }, [vista, token, partes]));
  const verMas = carga.datos?.hayMas && (
    <button className="boton-secundario ver-mas" disabled={!carga.error && carga.datos.filas.length < partes * POR_PAGINA}
      onClick={() => setPartes(carga.datos!.filas.length / POR_PAGINA + 1)}>Ver más</button>
  );
  return { carga, filas: carga.datos?.filas ?? null, verMas };
}

function Lista({ token }: { token: string }) {
  const { carga, filas: pedidos, verMas } = usePartes<ResumenPedido>("pedidos", token);
  if (!pedidos) return <EstadoCarga carga={carga} />;
  return (
    <section className="tarjeta">
      <div className="fila-resumen">
        <h2>Pedidos</h2>
        <Descargar token={token} clase="enlace" texto="Exportar a Excel" />
      </div>
      <EstadoCarga carga={carga} />
      {pedidos.length === 0 ? (
        <p className="gris">Todavía no hay pedidos. <a href={enlaceDe("nuevo")}>Crea el primero</a>.</p>
      ) : (
        <Tabla clase="clicable" columnas={["Folio", "Cliente", "Total", "Cobrado", "Estado"]} filas={pedidos.map((p) => ({
          clave: p.id,
          abrir: () => irA(p.id),
          celdas: [
            <><a href={enlaceDe(p.id)}><strong>{p.folio}</strong></a>{p.demo && <span className="etiqueta"> demo</span>}</>,
            <>{p.cliente}<span className="gris"> · {p.descripcion}</span></>,
            pesos(p.total), pesos(p.cobrado),
            <span className={`etiqueta ${p.liquidado ? "pagado" : "pendiente"}`}>{p.estado}</span>,
          ],
        }))} />
      )}
      {verMas}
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
  const [plantilla, setPlantilla] = useState<string | null>("30 / 40 / 30"); // null si se cambió a mano
  const [personalizando, setPersonalizando] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [guardando, setGuardando] = useState(false);

  const totalNum = Number(total.replace(/,/g, "")) || 0;
  const suma = etapas.reduce((s, e) => s + Number(e.pct || 0), 0);
  const montos = repartir(totalNum, etapas);
  const limite = Number(config.limite_cobro);

  const editar = (f: (es: EtapaForm[]) => EtapaForm[]) => {
    setPlantilla(null);
    setEtapas(f);
  };
  const cambiar = (i: number, campo: keyof EtapaForm, valor: string) =>
    editar((es) => es.map((e, j) => (j === i ? { ...e, [campo]: valor } : e)));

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
            <button type="button" key={k} className={`chip${plantilla === k ? " activo" : ""}`} aria-pressed={plantilla === k}
              onClick={() => { setEtapas(PLANTILLAS[k]); setPlantilla(k); setPersonalizando(false); }}>{k}</button>
          ))}
        </div>
      </div>
      {!personalizando ? (
        <>
          <ul className="reparto" aria-label="Etapas de pago">
            {etapas.map((e, i) => (
              <li key={i}>
                <span>{e.nombre} <span className="gris">· {e.pct}%</span></span>
                {totalNum > 0 && <strong>{pesos(montos[i])}{montos[i] > limite && <span className="aviso-chico"> · en partes</span>}</strong>}
              </li>
            ))}
          </ul>
          <button type="button" className="enlace personalizar" onClick={() => setPersonalizando(true)}>Personalizar etapas</button>
        </>
      ) : (
      <>
      <Tabla clase="etapas-form" columnas={["Etapa", "%", "Monto", "Al pagar, el cliente ve…", ""]} filas={etapas.map((e, i) => ({
        clave: i,
        celdas: [
          <input value={e.nombre} onChange={(ev) => cambiar(i, "nombre", ev.target.value)} required maxLength={80} aria-label="Nombre de la etapa" />,
          <input className="corto" inputMode="numeric" value={e.pct} onChange={(ev) => cambiar(i, "pct", ev.target.value.replace(/\D/g, ""))} aria-label="Porcentaje" />,
          <span className="mono">
            {pesos(montos[i] || 0)}
            {montos[i] > limite && <span className="aviso-chico" title="Se cobrará en varias partes"> · en partes</span>}
          </span>,
          <input value={e.al_pagar} onChange={(ev) => cambiar(i, "al_pagar", ev.target.value)} maxLength={80} aria-label="Estado al pagar" />,
          etapas.length > 1 && (
            <button type="button" className="enlace" aria-label={`Quitar ${e.nombre || `etapa ${i + 1}`}`}
              onClick={() => editar((es) => es.filter((_, j) => j !== i))}>quitar</button>
          ),
        ],
      }))} />
      <div className="fila-resumen">
        {etapas.length < 6
          ? <button type="button" className="enlace" onClick={() => editar((es) => [...es, { nombre: "", pct: "0", al_pagar: "" }])}>+ Agregar etapa</button>
          : <span />}
        <span className={suma === 100 ? "gris" : "texto-error"}>Suma: {suma}%</span>
      </div>
      </>
      )}
      <button className="boton-principal" disabled={guardando}>{guardando ? "Creando…" : "Crear pedido"}</button>
      {error && <p className="texto-error" role="alert">{error}</p>}
    </form>
  );
}

// Un pedido liquidado o cancelado ya no cambia solo
const refrescoPedido = (p: Pedido) =>
  p.liquidado || p.cancelado ? null : p.etapas.some((e) => e.cobro?.estado === "pendiente") ? 5_000 : 15_000;

function Detalle({ token, id }: { token: string; id: number }) {
  const carga = useCarga(useCallback(() => api.neg.get<Pedido>(`pedidos/${id}`, token), [id, token]), refrescoPedido);
  const { datos: p, poner } = carga;
  const [nota, setNota] = useState("");
  const [avanceTexto, setAvanceTexto] = useState("");
  const [mensaje, setMensaje] = useState<string | null>(null);
  const [avisos, setAvisos] = useState<string[]>([]);
  const archivo = useRef<HTMLInputElement>(null);

  if (!p) return <EstadoCarga carga={carga} />;
  const enlace = `${window.location.origin}/#/p/${p.token}`;
  const siguiente = p.etapas.find((e) => e.estado === "pendiente");
  const porCobrar = p.etapas.find((e) => e.estado === "por_cobrar");
  const nombre = p.cliente.split(" ")[0];
  // Un solo botón destacado: conectar pey, mandar el enlace o pedir la siguiente etapa
  const mandar = p.puede_cobrar && !!porCobrar && !p.cancelado;

  const accion = async (f: () => Promise<Pedido | { pedido: Pedido; avisos: string[] }>) => {
    setMensaje(null);
    try {
      const r = await f();
      if ("pedido" in r) {
        poner(r.pedido);
        setAvisos(r.avisos);
      } else poner(r);
    } catch (e) {
      setMensaje((e as Error).message);
    }
  };

  return (
    <div>
      <a className="enlace volver" href={enlaceDe("pedidos")}>
        <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true" style={{ verticalAlign: "-2px", marginRight: 4 }}>
          <path d="M10 3L5 8l5 5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        Pedidos
      </a>
      <EstadoCarga carga={carga} />
      <section className="tarjeta">
        <div className="fila-resumen apilada">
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
        {!p.puede_cobrar && !p.cancelado && (
          <div className="siguiente-paso">
            <p>Para que {nombre} pueda pagar, primero conecta tu cuenta de pey.</p>
            <a className="boton-principal" href={enlaceDe("cuenta")}>Conectar pey</a>
          </div>
        )}
        {mandar && <p className="siguiente-paso">Mándale el enlace a {nombre} para que pague “{porCobrar.nombre}” ({pesos(porCobrar.restante)}).</p>}
        <div className="enlace-cliente">
          <a className={`${mandar ? "boton-principal" : "boton-secundario"} boton-whatsapp`} href={`https://wa.me/?text=${encodeURIComponent(
            `Hola ${nombre}, aquí puedes ver tu pedido ${p.folio} de ${p.negocio} y pagar cada etapa con CoDi desde tu banco: ${enlace}`,
          )}`} target="_blank" rel="noreferrer">Mandar por WhatsApp</a>
          <button className="boton-secundario" onClick={async () => {
            setMensaje(await copiar(enlace) ? "Enlace copiado" : "No se pudo copiar. Selecciona el enlace y cópialo a mano.");
          }}>Copiar enlace</button>
          <a className="boton-secundario" href={`#/p/${p.token}`} target="_blank" rel="noreferrer">Ver como cliente</a>
          <input readOnly value={enlace} aria-label="Enlace para el cliente" onFocus={(e) => e.target.select()} />
        </div>
        <button className="enlace" onClick={() => {
          if (window.confirm("El enlace actual dejará de funcionar y tendrás que mandar el nuevo. ¿Generar otro?")) {
            accion(() => api.neg.post<Pedido>(`pedidos/${p.id}/enlace`, token)).then(() => setMensaje((m) => m ?? "Enlace nuevo listo: mándaselo a tu cliente"));
          }
        }}>Generar un enlace nuevo</button>
      </section>

      <section className="tarjeta">
        <h2>Etapas</h2>
        <Tabla columnas={["#", "Etapa", "Monto", "Pagado", "Estado"]} filas={p.etapas.map((e) => ({
          clave: e.orden,
          celdas: [e.orden, e.nombre, pesos(e.monto), pesos(e.pagado),
            <span className={`etiqueta ${e.estado === "pagada" ? "pagado" : e.estado === "por_cobrar" ? "pendiente" : ""}`}>
              {e.estado === "pagada" ? "pagada" : e.estado === "por_cobrar" ? (e.cobro?.estado === "pendiente" ? "esperando pago" : "por cobrar") : "pendiente"}
            </span>],
        }))} />
        {siguiente && !porCobrar && !p.cancelado && (
          <div className="habilitar">
            <label className="campo ancho">
              Nota para el cliente (opcional)
              <input value={nota} onChange={(e) => setNota(e.target.value)} maxLength={300} placeholder="Ya terminamos el armado; falta el acabado." />
            </label>
            <button className={p.puede_cobrar ? "boton-principal" : "boton-secundario"} onClick={() => accion(async () => {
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
            <Tabla columnas={["Parcialidad", "Fecha de pago", "Forma", "Saldo anterior", "Pagado", "Saldo insoluto"]}
              filas={p.complementos.map((c) => ({
                clave: c.num_parcialidad,
                celdas: [`${c.num_parcialidad} · ${c.etapa}`, c.fecha_pago.replace("T", " "), c.forma_pago,
                  pesos(c.saldo_anterior), pesos(c.importe_pagado), pesos(c.saldo_insoluto)],
              }))} />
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
  toca_pagar_mxn: string; pendientes_total: number;
  pendientes: { id: number; folio: string; cliente: string; etapa: string; monto: string; desde: string | null; toca: "pagar" | "avisar" }[];
  pagos_por_hora: number[]; pagos_por_dia: { dia: string; pagos: number }[]; devoluciones_pendientes: number;
}

const duracion = (s: number | null) => s === null ? "—" : s < 120 ? `${Math.round(s)} s` : s < 7200 ? `${Math.round(s / 60)} min` : `${(s / 3600).toFixed(1)} h`;

const cadaMedioMinuto = () => 30_000;

function hace(fecha: string) {
  const dias = Math.floor((Date.now() - new Date(fecha).getTime()) / 86_400_000);
  return dias < 1 ? "desde hoy" : `hace ${dias} ${dias === 1 ? "día" : "días"}`;
}

function PrimerosPasos({ pedidos, cuenta, simulado }: { pedidos: number; cuenta: CuentaNegocio; simulado: boolean }) {
  const pasos = [
    { hecho: pedidos > 0, vista: "nuevo" as Vista, titulo: "Crea tu primer pedido", boton: "Crear mi primer pedido",
      ayuda: "Solo pide cliente, total y descripción. Las etapas ya vienen listas." },
    ...(simulado ? [] : [{ hecho: cuenta.llave_lista, vista: "cuenta" as Vista, titulo: "Conecta tu cuenta de pey", boton: "Conectar pey",
      ayuda: "Con ella se generan los cobros CoDi. Sin ella tus clientes no pueden pagar." },
    { hecho: cuenta.webhook_listo, vista: "cuenta" as Vista, titulo: "Activa los avisos de pago", boton: "Activar avisos",
      ayuda: "Así cada pago se confirma al momento." }]), // el simulador cobra sin cuenta de pey
  ];
  const sigue = pasos.findIndex((p) => !p.hecho);
  if (sigue < 0) return null;
  return (
    <section className="tarjeta primeros-pasos">
      <h2>Primeros pasos</h2>
      <ol aria-label="Primeros pasos">
        {pasos.map((p, i) => (
          <li key={p.titulo} data-estado={p.hecho ? "hecho" : i === sigue ? "sigue" : "falta"}>
            <span className="paso-marca" aria-hidden="true">{p.hecho ? <Check /> : i + 1}</span>
            <div>
              <strong>{p.titulo}{p.hecho && <span className="solo-lector"> (listo)</span>}</strong>
              {!p.hecho && <span className="gris">{p.ayuda}</span>}
              {i === sigue && <a className="boton-principal" href={enlaceDe(p.vista)}>{p.boton}</a>}
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}

function Pendientes({ m }: { m: Metricas }) {
  const debe = Number(m.toca_pagar_mxn) > 0;
  return (
    <section className="tarjeta">
      <h2>{debe ? `${pesos(m.toca_pagar_mxn)} por pagar ahora` : "Nadie te debe por ahora"}</h2>
      {m.devoluciones_pendientes > 0 && (
        <p className="texto-error">{m.devoluciones_pendientes === 1 ? "Tienes 1 pago" : `Tienes ${m.devoluciones_pendientes} pagos`} por devolver. <a href={enlaceDe("pagos")}>Ver Pagos</a></p>
      )}
      {m.pendientes.length > 0 && (
        <ul className="pendientes">
          {m.pendientes.map((p) => {
            const accion = p.toca === "pagar" ? "Recordarle" : "Pedirle el pago";
            return (
              <li key={p.id}>
                <div>
                  <strong>{p.cliente}</strong>
                  <span className="gris">{p.etapa} · {p.toca === "avisar" ? "avísale cuando toque" : p.desde ? hace(p.desde) : "ya puede pagar"}</span>
                </div>
                <span className="monto">{pesos(p.monto)}</span>
                <a className="boton-secundario" href={enlaceDe(p.id)} aria-label={`${accion} a ${p.cliente}`}>{accion}</a>
              </li>
            );
          })}
        </ul>
      )}
      {m.pendientes_total > m.pendientes.length && (
        <a className="enlace" href={enlaceDe("pedidos")}>Ver todos los pedidos ({m.pendientes_total} pendientes)</a>
      )}
    </section>
  );
}

function Metricas({ token, cuenta, simulado }: { token: string; cuenta: CuentaNegocio; simulado: boolean }) {
  const carga = useCarga(useCallback(() => api.neg.get<Metricas>("metricas", token), [token]), cadaMedioMinuto);
  const m = carga.datos;
  if (!m) return <EstadoCarga carga={carga} />;
  const maxH = Math.max(1, ...m.pagos_por_hora);
  const maxD = Math.max(1, ...m.pagos_por_dia.map((d) => d.pagos));
  const reales = m.pedidos - m.pedidos_demo;
  return (
    <>
      <h2 className="solo-lector">Resumen</h2>
      <EstadoCarga carga={carga} />
      <PrimerosPasos pedidos={reales} cuenta={cuenta} simulado={simulado} />
      {reales > 0 && (
        <>
          <Pendientes m={m} />
          <div className="kpis">
            <div className="kpi"><span className="kpi-valor">{pesos(m.cobrado_mxn)}</span><span className="kpi-etiqueta">ya cobraste, de {pesos(m.vendido_mxn)} vendidos</span></div>
            <div className="kpi"><span className="kpi-valor">{pesos(m.por_cobrar_mxn)}</span><span className="kpi-etiqueta">falta cobrar, contando etapas que aún no tocan</span></div>
            {m.mediana_seg_etapa_a_pago !== null && (
              <div className="kpi"><span className="kpi-valor">{duracion(m.mediana_seg_etapa_a_pago)}</span><span className="kpi-etiqueta">suele tardar un cliente en pagar</span></div>
            )}
          </div>
        </>
      )}
      {m.cobros.generados > 0 && (
        <details className="tarjeta estadisticas">
          <summary>Ver más números</summary>
          <h3>Cobros</h3>
          <p>
            Generaste {m.cobros.generados} ({m.cobros.qr} por QR y {m.cobros.push} al celular): {m.cobros.pagados} se pagaron y {m.cobros.expirados} vencieron.
            {m.mediana_seg_qr_a_pago !== null && ` Desde que aparece el cobro, suelen pagarlo en ${duracion(m.mediana_seg_qr_a_pago)}.`}
          </p>
          <p className="gris">{m.pedidos} pedidos ({m.pedidos_demo} de demostración), {m.liquidados} liquidados.</p>
          <h3>Lo que costaría con tarjeta</h3>
          <p className="numero-grande">{pesos(m.comision_tarjeta_evitada_est_mxn)}</p>
          <p className="letra-chica">Comisiones estimadas que no pagaste, con el supuesto {m.supuesto_tarjeta} por cobro. Recibido con CoDi: {pesos(m.recibido_codi_mxn)}.</p>
          <h3>Pagos por hora (CDMX)</h3>
          <div className="barras" role="img" aria-label="Pagos por hora">
            {m.pagos_por_hora.map((v, h) => (
              <div key={h} className="barra-col" title={`${h}:00 · ${v}`}><div className="barra" style={{ height: `${(v / maxH) * 100}%` }} /><span>{h % 3 === 0 ? h : ""}</span></div>
            ))}
          </div>
          <h3>Pagos en los últimos 14 días</h3>
          <div className="barras" role="img" aria-label="Pagos por día">
            {m.pagos_por_dia.map((d) => (
              <div key={d.dia} className="barra-col" title={`${d.dia} · ${d.pagos}`}><div className="barra" style={{ height: `${(d.pagos / maxD) * 100}%` }} /><span>{d.dia.slice(8)}</span></div>
            ))}
          </div>
          <p><Descargar token={token} clase="boton-secundario" texto="Descargar Excel" /></p>
        </details>
      )}
    </>
  );
}

interface PagoSinAsignar {
  id: number; monto: string; moneda: string; concepto: string; pagado: string;
  clabe: string | null; clabe_disponible: boolean; clave_rastreo: string | null;
}

function SinAsignar({ token }: { token: string }) {
  const carga = useCarga(useCallback(() => api.neg.get<PagoSinAsignar[]>("pagos-sin-asignar", token), [token]));
  const [clabe, setClabe] = useState<Record<number, string>>({});
  const [error, setError] = useState<string | null>(null);
  const intentar = (f: () => Promise<void>) => {
    setError(null);
    f().catch((e) => setError((e as Error).message));
  };
  if (carga.error) return <EstadoCarga carga={carga} />;
  const pagos = carga.datos;
  if (!pagos?.length) return null; // casi nunca hay: no vale la pena anunciar que se está cargando
  return (
    <section className="tarjeta">
      <h2>Pagos sin pedido</h2>
      <p className="letra-chica">
        Entraron a tu cuenta con tu llave de pey, pero no corresponden a ningún cobro de Trama. Pueden ser de otro
        sistema que use la misma llave. Revísalos y márcalos cuando sepas de qué son.
      </p>
      {error && <p className="texto-error" role="alert">{error}</p>}
      <Tabla columnas={["Fecha", "Concepto", "Monto", "Rastreo", "CLABE", ""]} filas={pagos.map((p) => ({
        clave: p.id,
        celdas: [
          p.pagado.replace("T", " ").slice(0, 16), p.concepto || "—",
          p.moneda === "MXN" ? pesos(p.monto) : `${p.monto} ${p.moneda}`,
          <span className="mono">{p.clave_rastreo ?? "—"}</span>,
          <span className="mono">{clabe[p.id] ?? p.clabe ?? "—"}</span>,
          <>
            {p.clabe_disponible && !clabe[p.id] && (
              <button className="enlace" onClick={() => intentar(async () => {
                const r = await api.neg.post<{ clabe: string }>(`pagos-sin-asignar/${p.id}/clabe`, token);
                setClabe((c) => ({ ...c, [p.id]: r.clabe }));
              })}>ver CLABE</button>
            )}{" "}
            <button className="enlace" onClick={() => {
              if (!window.confirm(`¿Ya sabes de qué es este pago de ${p.monto} ${p.moneda}? Se quita de la lista y se borra su CLABE.`)) return;
              intentar(async () => {
                await api.neg.post(`pagos-sin-asignar/${p.id}/resuelto`, token);
                await carga.recargar();
              });
            }}>marcar revisado</button>
          </>,
        ],
      }))} />
    </section>
  );
}

function Pagos({ token }: { token: string }) {
  const { carga, filas: pagos, verMas } = usePartes<PagoAdmin>("pagos", token);
  const cargar = carga.recargar;
  const [devolviendo, setDevolviendo] = useState<PagoAdmin | null>(null);
  const [mensaje, setMensaje] = useState<string | null>(null);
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
      <EstadoCarga carga={carga} />
      {pagos?.length === 0 && <p className="gris">Todavía no hay pagos. Aparecen aquí en cuanto un cliente paga una etapa.</p>}
      {pagos && pagos.length > 0 && (
        <Tabla columnas={["Fecha", "Pedido", "Monto", "Devolución", "Rastreo", "CLABE", ""]} filas={pagos.map((p) => ({
          clave: p.id,
          celdas: [
            p.pagado.replace("T", " ").slice(0, 16), `${p.folio} · ${p.etapa}`, pesos(p.monto),
            <>
              {Number(p.por_devolver) > 0 && <div className="texto-error" title={p.motivo ?? ""}>Falta devolver {pesos(p.por_devolver)}</div>}
              {p.devoluciones.map((d) => (
                <div key={d.id}>
                  Devuelto {pesos(d.monto)}{d.clave_rastreo && <> · <span className="mono">{d.clave_rastreo}</span></>}
                  {d.se_puede_deshacer && <>{" "}<button className="enlace" onClick={() => deshacer(d.id, d.monto)}>deshacer</button></>}
                </div>
              ))}
              {Number(p.por_devolver) === 0 && p.devoluciones.length === 0 && "—"}
            </>,
            <span className="mono">{p.clave_rastreo ?? "—"}</span>,
            <span className="mono">{p.clabe ?? "—"}</span>,
            Number(p.devolvible) > 0 && (
              <button className="enlace" aria-label={`Devolver el pago de ${pesos(p.monto)} de ${p.folio}`}
                onClick={() => { setMensaje(null); setDevolviendo(p); }}>devolver…</button>
            ),
          ],
        }))} />
      )}
      {verMas}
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
