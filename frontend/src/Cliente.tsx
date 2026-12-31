import { useCallback, useEffect, useRef, useState } from "react";
import { QRCodeCanvas, QRCodeSVG } from "qrcode.react";
import { api, ApiError, fechaCorta, pesos, type ApiCliente, type Cobro, type Config, type Etapa, type Pedido } from "./api";
import { EstadoCarga, useCarga, useSondeo } from "./carga";
import { Bienvenida, Encabezado, Espera, Festejo, Fondo, useMarca } from "./marca/piezas";
import { guardarMarca, recordarMarca, type Marca } from "./marca/tema";
import Opciones from "./Opciones";

const enCelular = () => window.matchMedia("(pointer: coarse)").matches;
// El primer minuto es cuando más se paga; después se pregunta menos seguido
const ritmo = (transcurrido: number) => (transcurrido < 60_000 ? 3_000 : 10_000);

function mmss(ms: number) {
  const s = Math.max(0, Math.floor(ms / 1000));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

// Palomita en SVG; con `dibujar` se traza al aparecer
export function Check({ dibujar = false }: { dibujar?: boolean }) {
  return (
    <svg className={`check${dibujar ? " dibujar" : ""}`} viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path d="M5 12.5l4.5 4.5L19 7.5" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

type Recien = { orden: number; monto: string | null; estado: string; completa: boolean };

export default function Cliente({ token, config, demostracion, marca: fija }: {
  token: string; config: Config; demostracion?: ApiCliente; marca?: Marca | null; // la demostración trae la suya
}) {
  const servidor = demostracion ?? api;
  const carga = useCarga(useCallback(() => servidor.pedido(token), [servidor, token]));
  const { datos: pedido, recargar, poner } = carga;
  const [recordada] = useState(() => (demostracion ? null : recordarMarca(token)));
  const marca = (demostracion ? fija : pedido ? pedido.marca : recordada) ?? null;
  useMarca(marca);
  useEffect(() => {
    if (pedido && !demostracion) guardarMarca(token, pedido.marca ?? null);
  }, [pedido, demostracion, token]);
  const [fallo, setFallo] = useState<ApiError | null>(null); // de la última consulta mientras espera el pago
  const [errorDemo, setErrorDemo] = useState<string | null>(null);

  // Mientras haya un cobro esperando pago se pregunta por la versión, que pesa poco; el pedido solo si cambió
  const vivo = pedido?.etapas.find((e) => e.cobro?.estado === "pendiente" || e.cobro?.estado === "creando")?.cobro;
  useSondeo(async () => {
    try {
      const { version } = await servidor.estado(token);
      setFallo(null);
      if (version !== pedido?.version || carga.error) await recargar();
    } catch (e) {
      setFallo(e as ApiError);
    }
  }, vivo ? ritmo : null, vivo?.id);

  // Solo presentación: detecta un pago que llegó mientras la página estaba abierta para celebrarlo
  const previo = useRef<Pedido | null>(null);
  const [recien, setRecien] = useState<Recien | null>(null);
  useEffect(() => {
    const antes = previo.current;
    previo.current = pedido;
    if (!antes || !pedido || antes.token !== pedido.token) return;
    for (const e of pedido.etapas) {
      const a = antes.etapas.find((x) => x.orden === e.orden);
      if (a && Number(e.pagado) > Number(a.pagado)) {
        setRecien({ orden: e.orden, monto: a.cobro?.monto ?? null, estado: pedido.estado, completa: e.estado === "pagada" });
        navigator.vibrate?.(80);
        return;
      }
    }
    if (recien && pedido.etapas.some((e) => e.estado === "por_cobrar" && e.orden !== recien.orden)) setRecien(null);
  }, [pedido]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!pedido) return carga.error ? <EstadoCarga carga={carga} /> : <Espera marca={marca} texto="Cargando tu pedido…" />;
  const sinActualizar = vivo ? fallo ?? carga.error : carga.error;

  const avance = Number(pedido.total) > 0 ? (Number(pedido.cobrado) / Number(pedido.total)) * 100 : 0;
  const porCobrar = pedido.etapas.find((e) => e.estado === "por_cobrar");
  const siguientePendiente = pedido.etapas.find((e) => e.estado === "pendiente");

  return (
    <div className="cliente">
      {marca && (
        <>
          <Fondo marca={marca} />
          {!demostracion && <Bienvenida marca={marca} negocio={pedido.negocio} visita={token} />}
          {recien && <Festejo key={recien.orden} marca={marca} />}
          <Encabezado marca={marca} negocio={pedido.negocio} />
        </>
      )}
      <h1>{pedido.descripcion}</h1>
      <p className="meta">Hola {pedido.cliente}, este es tu pedido {pedido.folio} de <strong>{pedido.negocio}</strong></p>

      {sinActualizar && (
        <p className="nota sin-conexion" role="alert">
          {sinActualizar.status === 0 ? "Sin conexión" : "No pudimos actualizar tu pedido"}
          {vivo ? ", reintentando… Si ya pagaste, tu pago se registra aunque cierres esta página." : "."}
          {!vivo && <>{" "}<button className="enlace" onClick={recargar}>Reintentar</button></>}
        </p>
      )}

      {/* Lo primero es lo que el cliente vino a hacer; el avance y el detalle van después */}
      {recien && !pedido.liquidado && (
        <div className="confirmacion" role="status">
          <span className="confirmacion-icono"><Check dibujar /></span>
          <div>
            <strong>¡Pago recibido{recien.monto ? ` por ${pesos(recien.monto)}` : ""}!</strong>
            <span>{recien.completa ? `Tu pedido ahora está: ${recien.estado}.` : "Ya quedó registrado; falta otra parte de esta etapa."}</span>
          </div>
        </div>
      )}
      {pedido.liquidado && (
        <section className="tarjeta exito" role={recien ? "status" : undefined}>
          <div className="exito-icono" aria-hidden="true"><Check dibujar /></div>
          <h2>Pedido liquidado</h2>
          <p>{recien?.monto && `Recibimos tu pago de ${pesos(recien.monto)}. `}Todas las etapas están pagadas. {marca?.textos.gracias ?? "¡Gracias por tu compra!"}</p>
        </section>
      )}
      {porCobrar && !pedido.cancelado && (
        <section className="tarjeta toca-pagar" aria-labelledby="toca-pagar">
          <div className="etapa-titulo">
            <h2 id="toca-pagar">Te toca pagar: {porCobrar.nombre}</h2>
            <span>{pesos(porCobrar.restante)}</span>
          </div>
          {demostracion ? <p className="letra-chica">Es una demostración: aquí no se cobra dinero.</p> : pedido.demo && (
            <p className="letra-chica">Es una demostración: esta etapa vale {pesos(porCobrar.monto)}, pero solo se cobra {pesos(porCobrar.a_cobrar)} real.</p>
          )}
          {pedido.puede_cobrar
            ? <Pago key={porCobrar.orden} marca={marca} pedido={pedido} etapa={porCobrar} config={config} servidor={servidor} demostracion={!!demostracion} onCambio={poner} recargar={recargar} />
            : <p className="nota">{pedido.negocio} todavía no activa sus cobros con CoDi. Avísale y vuelve a abrir este enlace para pagar.</p>}
        </section>
      )}
      {!porCobrar && siguientePendiente && !pedido.cancelado && (pedido.demo ? (
        <section className="tarjeta demo-taller">
          <h2>Ahora eres el taller</h2>
          <p>En un pedido real, el negocio avisa desde su panel cuando ya toca cobrar la siguiente etapa.</p>
          <button className="boton-principal" onClick={async () => {
            setErrorDemo(null);
            try {
              poner(await servidor.demoAvanzar(token));
            } catch (e) {
              setErrorDemo((e as Error).message);
            }
          }}>
            Avisar que “{siguientePendiente.nombre}” ya se puede pagar
          </button>
          {errorDemo && <p className="texto-error" role="alert">{errorDemo}</p>}
        </section>
      ) : (
        <p className="sin-pagos">Por ahora no tienes nada que pagar. {pedido.negocio} te avisará cuando toque {siguientePendiente.nombre}.</p>
      ))}

      <section className="tarjeta resumen-pedido">
        <div className="fila-resumen">
          <div>
            <span className="etiqueta-chica">Estado</span>
            <strong className={`estado-pedido ${pedido.liquidado ? "ok" : ""}`}>{pedido.estado}</strong>
          </div>
          <div className="derecha">
            <span className="etiqueta-chica">Pagado</span>
            <strong className="monto-pagado">{pesos(pedido.cobrado)} <span className="gris">de {pesos(pedido.total)}</span></strong>
          </div>
        </div>
        <div className="barra-progreso" role="progressbar" aria-label="Avance del pago" aria-valuenow={Math.round(avance)} aria-valuemin={0} aria-valuemax={100}
          style={{ "--pasos": pedido.etapas.length } as React.CSSProperties}>
          <div style={{ "--avance": avance / 100 } as React.CSSProperties} />
        </div>
      </section>

      <ol className="etapas">
        {pedido.etapas.map((e, i) => (
          <li key={e.orden} className={`etapa ${e.estado}${recien?.orden === e.orden ? " recien" : ""}`}
            style={{ animation: "entrar 260ms var(--ease-out) both", animationDelay: `${[60, 110, 150, 180, 200, 215][i] ?? 215}ms` }}>
            <span className="etapa-marca" aria-hidden="true">
              {e.estado === "pagada" ? <Check dibujar={recien?.orden === e.orden} /> : e.orden}
            </span>
            <div className="etapa-cuerpo">
              <div className="etapa-titulo">
                <strong>{e.nombre}</strong>
                <span>{pesos(e.monto)}</span>
              </div>
              <span className="etapa-detalle">
                {e.estado === "pagada"
                  ? `Pagada ${e.liquidada ? fechaCorta(e.liquidada) : ""}${e.al_pagar ? ` · ${e.al_pagar}` : ""}`
                  : e.estado === "por_cobrar"
                    ? Number(e.pagado) > 0 ? `Pagado ${pesos(e.pagado)} · faltan ${pesos(e.restante)}` : "Es la que toca pagar"
                    : `${Number(e.pagado) > 0 ? `Pagado ${pesos(e.pagado)} · ` : ""}Se cobra cuando el negocio avise`}
              </span>
            </div>
          </li>
        ))}
      </ol>

      {marca?.mostrar_historial !== false && <section className="tarjeta">
        <h2>Historial</h2>
        <ul className="historial">
          {pedido.avances.map((a, i) => (
            <li key={i} className={`av-${a.tipo}`}>
              <span className="historial-fecha">{fechaCorta(a.fecha)}</span>
              <span>{a.texto}</span>
            </li>
          ))}
        </ul>
      </section>}
      {marca?.textos.pie && <p className="marca-pie">{marca.textos.pie}</p>}
    </div>
  );
}

// Para quien nunca ha pagado con CoDi: qué necesita, qué va a pasar y qué hacer si su banco no lo tiene
function PrimeraVez({ metodo, monto, negocio }: { metodo: "qr" | "push"; monto: string; negocio: string }) {
  return (
    <details className="ayuda">
      <summary>¿Primera vez con CoDi?</summary>
      <ol>
        <li>Activa CoDi en la app de tu banco{metodo === "push" && ", con el celular que escribas aquí"}.</li>
        <li>{metodo === "push"
          ? <>Toca Pagar. Te llega una solicitud de {monto} en la app de tu banco.</>
          : <>Toca Pagar y escanea el código desde la app de tu banco, en CoDi o “Pagar con QR”.</>}</li>
        <li>Revisa que diga {monto} y autoriza. Esta página se actualiza sola.</li>
      </ol>
      <p>¿Tu banco no tiene CoDi? Pregúntale a {negocio} cómo más puedes pagar.</p>
    </details>
  );
}

function GuardarQR({ cobro, nombre }: { cobro: Cobro; nombre: string }) {
  const lienzo = useRef<HTMLCanvasElement>(null);
  if (cobro.qr_image) {
    return <a className="enlace" href={`data:image/png;base64,${cobro.qr_image}`} download={nombre}>Guardar imagen del QR</a>;
  }
  if (!cobro.qr_string) return null;
  return (
    <>
      <QRCodeCanvas ref={lienzo} value={cobro.qr_string} size={720} level="M" marginSize={4} hidden style={{ display: "none" }} />
      <button className="enlace" onClick={() => {
        if (lienzo.current) Object.assign(document.createElement("a"), { href: lienzo.current.toDataURL(), download: nombre }).click();
      }}>Guardar imagen del QR</button>
    </>
  );
}

function Pago({ marca, pedido, etapa, config, servidor, demostracion, onCambio, recargar }: {
  marca: Marca | null;
  pedido: Pedido;
  etapa: Etapa;
  config: Config;
  servidor: ApiCliente;
  demostracion: boolean;
  onCambio: (p: Pedido) => void;
  recargar: () => Promise<void>;
}) {
  const [celular] = useState(enCelular);
  const [metodo, setMetodo] = useState<"qr" | "push">(celular ? "push" : "qr");
  const [telefono, setTelefono] = useState(demostracion ? "5500000000" : ""); // nadie debe dar su número en la demostración
  const [cargando, setCargando] = useState(false);
  const [generando, setGenerando] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [ahora, setAhora] = useState(Date.now());
  const [cambiando, setCambiando] = useState(false);
  const campoTelefono = useRef<HTMLInputElement>(null);
  const cobro = etapa.cobro?.estado === "pendiente" ? etapa.cobro : null;

  useEffect(() => {
    if (!cobro) return;
    setAhora(Date.now());
    const t = setInterval(() => setAhora(Date.now()), 1000);
    return () => clearInterval(t);
  }, [cobro?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    setCambiando(false);
    setAviso(null);
  }, [cobro?.id]);

  const restante = cobro ? new Date(cobro.expira).getTime() - ahora : 0;
  const vigencia = cobro ? new Date(cobro.expira).getTime() - new Date(cobro.creado).getTime() : 0;
  const fraccion = vigencia > 0 ? Math.min(1, Math.max(0, restante / vigencia)) : 0;
  useEffect(() => {
    if (cobro && restante <= 0) recargar();
  }, [cobro && restante <= 0]); // eslint-disable-line react-hooks/exhaustive-deps

  const intentar = async (f: () => Promise<void>) => {
    setError(null);
    setAviso(null);
    setCargando(true);
    try {
      await f();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setCargando(false);
    }
  };
  const generar = (ev: React.FormEvent) => {
    ev.preventDefault();
    if (metodo === "push" && telefono.length !== 10) {
      setError("Escribe los 10 dígitos de tu celular.");
      campoTelefono.current?.focus();
      return;
    }
    crear();
  };
  const crear = () => intentar(async () => {
    setGenerando(true);
    try {
      onCambio(await servidor.cobrar(pedido.token, etapa.orden, metodo, metodo === "push" ? telefono : null, cambiando));
    } catch (e) {
      await recargar(); // el cobro anterior pudo cambiar aunque el nuevo no se haya creado
      throw e;
    } finally {
      setGenerando(false);
    }
  });
  const comprobar = () => intentar(async () => {
    const p = await servidor.comprobar(pedido.token, etapa.orden);
    onCambio(p);
    if (p.etapas.find((e) => e.orden === etapa.orden)?.cobro?.id === cobro?.id) {
      setAviso("Todavía no vemos tu pago. Suele tardar unos segundos y esta página se actualiza sola.");
    }
  });

  const enPartes = !pedido.demo && Number(etapa.a_cobrar) < Number(etapa.restante);

  // El reloj cambia cada segundo; al lector de pantalla solo se le dicen estos tres momentos
  const preparando = generando || (etapa.cobro?.estado === "creando" && !cargando);
  const metodoPedido = generando ? metodo : etapa.cobro?.metodo;
  const anuncio = preparando ? "Preparando tu cobro." : cobro
    ? restante > 60_000 ? `Tu cobro de ${pesos(cobro.monto)} está listo para pagar.` : "Queda menos de un minuto para pagar."
    : etapa.cobro?.estado === "expirado" ? "El cobro venció sin pago." : "";

  let contenido;
  if (preparando) {
    // Misma estructura que el cobro listo: React conserva el recuadro y la página no brinca cuando llega el QR
    contenido = (
      <div className="cobro">
        <h3>Preparando tu cobro</h3>
        {metodoPedido === "push" ? <Espera marca={marca} texto="Mandando el cobro a tu celular…" /> : (
          <>
            <div className="qr" aria-hidden="true"><div className="hueso hueso-qr" /></div>
            <p className="instruccion">Generando tu código QR…</p>
          </>
        )}
        <div className="huesos" aria-hidden="true"><div className="hueso" /><div className="hueso corto" /></div>
      </div>
    );
  } else if (cobro && !cambiando) {
    contenido = (
      <div className="cobro">
        <h3>Paga <strong>{pesos(cobro.monto)}</strong> desde tu banco</h3>
        {cobro.metodo === "qr" ? (
          <>
            <div className="qr">
              {cobro.qr_image ? (
                <img src={`data:image/png;base64,${cobro.qr_image}`} alt="Código QR CoDi para pagar" width={220} height={220} />
              ) : cobro.qr_string ? (
                <QRCodeSVG value={cobro.qr_string} size={220} level="M" marginSize={4} title="Código QR CoDi para pagar" />
              ) : null}
            </div>
            <p className="instruccion">
              Abre la app de tu banco, entra a <strong>CoDi</strong> o “Pagar con QR” y escanea{celular && " desde otro dispositivo"}.
            </p>
            {celular && (
              <p className="letra-chica">
                <GuardarQR cobro={cobro} nombre={`codi-${pedido.folio}.png`} /> Sirve si la app de tu banco puede leer un QR desde la galería.
              </p>
            )}
          </>
        ) : (
          <p className="instruccion">Te enviamos una solicitud de cobro CoDi{cobro.telefono ? <> al celular que termina en <strong>{cobro.telefono}</strong></> : null}. Ábrela en la app de tu banco y autoriza el pago.</p>
        )}
        <div className="esperando">
          <div className="esperando-fila">
            <span className="punto" aria-hidden="true" /> Esperando tu pago <span className="gris">· vence en {mmss(restante)}</span>
          </div>
          <div className={`vence${fraccion < 0.2 ? " urgente" : ""}`} aria-hidden="true"><div style={{ "--resta": fraccion } as React.CSSProperties} /></div>
        </div>
        {(demostracion || config.simulado) && (
          <button className={demostracion ? "boton-principal" : "boton-simular"} disabled={cargando}
            onClick={() => intentar(async () => { await servidor.simularPago(cobro.id); await recargar(); })}>
            {demostracion ? "Simular mi pago" : "Simular pago (solo modo simulado)"}
          </button>
        )}
        <div className="acciones-cobro">
          <button className="boton-secundario" disabled={cargando} onClick={comprobar}>{cargando ? "Un momento…" : "Ya pagué"}</button>
          <button className="enlace" onClick={() => { setError(null); setMetodo(cobro.metodo); setCambiando(true); }}>
            Cambiar número o forma de pago
          </button>
        </div>
        {error && <p className="texto-error" role="alert">{error}</p>}
      </div>
    );
  } else {
    contenido = (
      <form className="opciones-pago" onSubmit={generar} noValidate>
        {cambiando && (
          <p className="nota">
            Vas a generar otro cobro. El anterior deja de mostrarse aquí: paga solo el nuevo.{" "}
            <button type="button" className="enlace" onClick={() => setCambiando(false)}>Volver al cobro actual</button>
          </p>
        )}
        {enPartes && (
          <p className="nota">
            Esta etapa se paga en partes de hasta {pesos(config.limite_cobro)} por el límite de CoDi de algunos bancos.
          </p>
        )}
        {etapa.cobro?.estado === "expirado" && <p className="nota">El cobro anterior venció sin pago. Genera uno nuevo.</p>}
        <Opciones nombre={`metodo-${etapa.orden}`} etiqueta="Forma de pago" valor={metodo} cambiar={setMetodo}
          opciones={celular
            ? [["push", "Cobro a mi celular"], ["qr", "Pagar desde otro dispositivo"]]
            : [["qr", "Escanear QR"], ["push", "Cobro a mi celular"]]} />
        {metodo === "push" && (
          <label className="campo">
            Celular registrado en CoDi (10 dígitos)
            <input ref={campoTelefono} type="tel" inputMode="numeric" autoComplete="tel-national" maxLength={10} value={telefono}
              aria-describedby={error ? "error-pago" : undefined}
              onChange={(e) => { setTelefono(e.target.value.replace(/\D/g, "")); setError(null); }} placeholder="5512345678" />
          </label>
        )}
        {error && <p className="texto-error" id="error-pago" role="alert">{error}</p>}
        <button className="boton-principal" disabled={cargando}>
          Pagar {pesos(etapa.a_cobrar)} con CoDi
        </button>
        <PrimeraVez metodo={metodo} monto={pesos(etapa.a_cobrar)} negocio={pedido.negocio} />
        <p className="letra-chica">
          El pago va directo de tu cuenta a la de {pedido.negocio}, al instante y sin comisión. Ver{" "}
          <a href="#/privacidad">aviso de privacidad</a>.
        </p>
      </form>
    );
  }
  return (
    <>
      <p className="solo-lector" role="status">{anuncio}</p>
      {contenido}
      <p className="texto-aviso" role="status">{aviso}</p>
    </>
  );
}
