import { useCallback, useEffect, useRef, useState } from "react";
import { QRCodeSVG } from "qrcode.react";
import { api, fechaCorta, pesos, type Config, type Etapa, type Pedido } from "./api";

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

export default function Cliente({ token, config }: { token: string; config: Config }) {
  const [pedido, setPedido] = useState<Pedido | null>(null);
  const [error, setError] = useState<string | null>(null);

  const cargar = useCallback(async () => {
    try {
      setPedido(await api.pedido(token));
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [token]);

  useEffect(() => {
    cargar();
  }, [cargar]);

  // Mientras haya un cobro esperando pago, preguntamos cada 3 s
  const esperando = pedido?.etapas.some((e) => e.cobro?.estado === "pendiente" || e.cobro?.estado === "creando") ?? false;
  useEffect(() => {
    if (!esperando) return;
    const t = setInterval(cargar, 3000);
    return () => clearInterval(t);
  }, [esperando, cargar]);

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
        return;
      }
    }
    if (recien && pedido.etapas.some((e) => e.estado === "por_cobrar" && e.orden !== recien.orden)) setRecien(null);
  }, [pedido]); // eslint-disable-line react-hooks/exhaustive-deps

  if (error && !pedido) return <div className="tarjeta error">{error}</div>;
  if (!pedido) return <p className="cargando">Cargando tu pedido…</p>;

  const avance = Number(pedido.total) > 0 ? (Number(pedido.cobrado) / Number(pedido.total)) * 100 : 0;
  const porCobrar = pedido.etapas.find((e) => e.estado === "por_cobrar");
  const siguientePendiente = pedido.etapas.find((e) => e.estado === "pendiente");

  return (
    <div className="cliente">
      <h1>{pedido.descripcion}</h1>
      <p className="meta"><strong>{pedido.negocio}</strong> · Pedido {pedido.folio}</p>
      <p className="subtitulo-izq">Hola {pedido.cliente}, aquí ves el avance de tu pedido y pagas cada etapa cuando toca.</p>

      {pedido.demo && (
        <div className="aviso-demo" role="note">
          <strong>Pedido de demostración.</strong> Los montos de las etapas son los de un pedido real, pero para que la
          prueba no cueste, cada pago se cobra en {pesos(pedido.precio_demo ?? "1")} con CoDi real. El monto exacto se
          muestra antes de pagar.
        </div>
      )}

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
        <div className="barra-progreso" role="progressbar" aria-valuenow={Math.round(avance)} aria-valuemin={0} aria-valuemax={100}>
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
                    ? Number(e.pagado) > 0 ? `Pagado ${pesos(e.pagado)} · faltan ${pesos(e.restante)}` : "Toca pagar esta etapa"
                    : `${Number(e.pagado) > 0 ? `Pagado ${pesos(e.pagado)} · ` : ""}Se cobra cuando el negocio avise`}
              </span>
              {recien?.orden === e.orden && (
                <div className="confirmacion" role="status">
                  <span className="confirmacion-icono"><Check dibujar /></span>
                  <div>
                    <strong>¡Pago recibido{recien.monto ? ` por ${pesos(recien.monto)}` : ""}!</strong>
                    <span>{recien.completa ? `Tu pedido ahora está: ${recien.estado}.` : "Ya quedó registrado; falta otra parte de esta etapa."}</span>
                  </div>
                </div>
              )}
              {e.estado === "por_cobrar" && !pedido.cancelado && (
                <Pago pedido={pedido} etapa={e} config={config} onCambio={setPedido} recargar={cargar} />
              )}
            </div>
          </li>
        ))}
      </ol>

      {pedido.demo && !porCobrar && siguientePendiente && (
        <section className="tarjeta demo-taller">
          <h2>Ahora eres el taller</h2>
          <p>En un pedido real, el negocio avisa desde su panel cuando ya toca cobrar la siguiente etapa.</p>
          <button className="boton-secundario" onClick={async () => setPedido(await api.demoAvanzar(token))}>
            Avisar que “{siguientePendiente.nombre}” ya se puede pagar
          </button>
        </section>
      )}

      {pedido.liquidado && (
        <section className="tarjeta exito">
          <div className="exito-icono" aria-hidden="true"><Check dibujar /></div>
          <h2>Pedido liquidado</h2>
          <p>Todas las etapas están pagadas. ¡Gracias por tu compra!</p>
        </section>
      )}

      <section className="tarjeta">
        <h2>Historial</h2>
        <ul className="historial">
          {pedido.avances.map((a, i) => (
            <li key={i} className={`av-${a.tipo}`}>
              <span className="historial-fecha">{fechaCorta(a.fecha)}</span>
              <span>{a.texto}</span>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}

function Pago({ pedido, etapa, config, onCambio, recargar }: {
  pedido: Pedido;
  etapa: Etapa;
  config: Config;
  onCambio: (p: Pedido) => void;
  recargar: () => Promise<void>;
}) {
  const [metodo, setMetodo] = useState<"qr" | "push">("qr");
  const [telefono, setTelefono] = useState("");
  const [cargando, setCargando] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [ahora, setAhora] = useState(Date.now());
  const [cambiando, setCambiando] = useState(false);
  const cobro = etapa.cobro?.estado === "pendiente" ? etapa.cobro : null;

  useEffect(() => {
    if (!cobro) return;
    const t = setInterval(() => setAhora(Date.now()), 1000);
    return () => clearInterval(t);
  }, [cobro]);

  useEffect(() => {
    setCambiando(false);
  }, [cobro?.id]);

  const restante = cobro ? new Date(cobro.expira).getTime() - ahora : 0;
  const vigencia = cobro ? new Date(cobro.expira).getTime() - new Date(cobro.creado).getTime() : 0;
  const fraccion = vigencia > 0 ? Math.min(1, Math.max(0, restante / vigencia)) : 0;
  useEffect(() => {
    if (cobro && restante <= 0) recargar();
  }, [cobro && restante <= 0]); // eslint-disable-line react-hooks/exhaustive-deps

  const generar = async () => {
    setError(null);
    setCargando(true);
    try {
      onCambio(await api.cobrar(pedido.token, etapa.orden, metodo, metodo === "push" ? telefono : null, cambiando));
    } catch (e) {
      setError((e as Error).message);
      await recargar(); // el cobro anterior pudo cambiar aunque el nuevo no se haya creado
    } finally {
      setCargando(false);
    }
  };

  const enPartes = !pedido.demo && Number(etapa.a_cobrar) < Number(etapa.restante);

  if (etapa.cobro?.estado === "creando" && !cargando) {
    return <p className="nota" role="status">Generando tu cobro…</p>;
  }

  if (cobro && !cambiando) {
    return (
      <div className="cobro" aria-live="polite">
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
            <p className="instruccion">Abre la app de tu banco, entra a <strong>CoDi</strong> o “Pagar con QR” y escanea.</p>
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
        {config.simulado && (
          <button className="boton-simular" onClick={async () => { await api.simularPago(cobro.id); await recargar(); }}>
            Simular pago (solo modo simulado)
          </button>
        )}
        <button className="enlace" onClick={() => { setError(null); setMetodo(cobro.metodo); setCambiando(true); }}>
          Cambiar número o forma de pago
        </button>
      </div>
    );
  }

  return (
    <div className="opciones-pago">
      {cambiando && (
        <p className="nota">
          Vas a generar otro cobro. El anterior deja de mostrarse aquí: paga solo el nuevo.{" "}
          <button className="enlace" onClick={() => setCambiando(false)}>Volver al cobro actual</button>
        </p>
      )}
      {enPartes && (
        <p className="nota">
          Esta etapa se paga en partes de hasta {pesos(config.limite_cobro)} por el límite de CoDi de algunos bancos.
        </p>
      )}
      {etapa.cobro?.estado === "expirado" && <p className="nota">El cobro anterior venció sin pago. Genera uno nuevo.</p>}
      <div className="selector" role="radiogroup" aria-label="Forma de pago">
        <button role="radio" aria-checked={metodo === "qr"} className={metodo === "qr" ? "activo" : ""} onClick={() => setMetodo("qr")}>
          Escanear QR
        </button>
        <button role="radio" aria-checked={metodo === "push"} className={metodo === "push" ? "activo" : ""} onClick={() => setMetodo("push")}>
          Cobro a mi celular
        </button>
      </div>
      {metodo === "push" && (
        <label className="campo">
          Celular registrado en CoDi (10 dígitos)
          <input inputMode="numeric" autoComplete="tel-national" maxLength={10} value={telefono}
            onChange={(e) => setTelefono(e.target.value.replace(/\D/g, ""))} placeholder="5512345678" />
        </label>
      )}
      <button className="boton-principal" onClick={generar} disabled={cargando || (metodo === "push" && telefono.length !== 10)}>
        {cargando ? "Generando cobro…" : `Pagar ${pesos(etapa.a_cobrar)} con CoDi`}
      </button>
      {pedido.demo && <p className="letra-chica">Demo: la etapa vale {pesos(etapa.monto)}; se cobra {pesos(etapa.a_cobrar)}.</p>}
      {error && <p className="texto-error" role="alert">{error}</p>}
      <p className="letra-chica">
        El pago va directo de tu cuenta a la de {pedido.negocio}, al instante y sin comisión. Ver{" "}
        <a href="#/privacidad">aviso de privacidad</a>.
      </p>
    </div>
  );
}
