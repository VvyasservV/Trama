import { useEffect, useRef, useState } from "react";
import { api, ApiError, pesos, type PagoAdmin } from "./api";

/** Anota una devolución que el negocio ya hizo desde su banco. Trama no mueve el dinero. */
export default function Devolver({ token, pago, cerrar }: {
  token: string; pago: PagoAdmin; cerrar: (registrada: boolean) => void;
}) {
  const sobra = Number(pago.por_devolver) > 0;
  const dialogo = useRef<HTMLDialogElement>(null);
  const [monto, setMonto] = useState(sobra ? pago.por_devolver : pago.devolvible);
  const [rastreo, setRastreo] = useState("");
  const [clabe, setClabe] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);
  useEffect(() => { dialogo.current?.showModal(); }, []);

  const intentar = async (f: () => Promise<void>) => {
    setError(null);
    try {
      await f();
    } catch (e) {
      // El diálogo taparía el formulario para volver a entrar
      if (e instanceof ApiError && e.status === 401) return cerrar(false);
      setError((e as Error).message);
    }
  };
  const registrar = (e: React.FormEvent) => {
    e.preventDefault();
    setEnviando(true);
    intentar(async () => {
      await api.neg.post(`pagos/${pago.id}/devoluciones`, token, { monto, clave_rastreo: rastreo });
      cerrar(true);
    }).finally(() => setEnviando(false));
  };
  const deLaEtapa = Number(monto.replace(/,/g, "")) - Number(pago.por_devolver);

  return (
    <dialog ref={dialogo} className="dialogo" aria-labelledby="titulo-devolver" onCancel={() => cerrar(false)}>
      <h2 id="titulo-devolver">Registrar una devolución</h2>
      <p className="meta">{pago.cliente} · {pago.folio} · {pago.etapa}</p>
      <p>Primero haz el SPEI desde tu banco. Trama no mueve dinero: aquí solo queda anotado, y tu cliente lo ve en su pedido.</p>
      <dl className="datos-cuenta">
        <dt>Pagó</dt><dd>{pesos(pago.monto)}</dd>
        {sobra && <><dt>De más</dt><dd>{pesos(pago.por_devolver)}</dd></>}
        <dt>CLABE</dt>
        <dd>
          <span className="mono">{clabe ?? pago.clabe ?? "Pídesela a tu cliente"}</span>{" "}
          {pago.clabe_disponible && !clabe && (
            <button type="button" className="enlace" onClick={() => intentar(async () => {
              const r = await api.neg.post<{ clabe: string }>(`pagos/${pago.id}/clabe`, token, { devolver_aplicado: !sobra });
              setClabe(r.clabe);
            })}>ver completa</button>
          )}
        </dd>
      </dl>
      <form onSubmit={registrar}>
        <label className="campo ancho">Monto devuelto (MXN)
          <input inputMode="decimal" value={monto} onChange={(e) => setMonto(e.target.value.replace(/[^\d.,]/g, ""))} required />
        </label>
        <label className="campo ancho">Clave de rastreo del SPEI
          <input value={rastreo} onChange={(e) => setRastreo(e.target.value)} maxLength={30} autoComplete="off" spellCheck={false} />
          <span className="letra-chica">Déjala vacía si devolviste en efectivo.</span>
        </label>
        {deLaEtapa > 0 && (
          <p className="nota">
            {pesos(deLaEtapa)} ya contaban para “{pago.etapa}”. Al devolverlos, la etapa vuelve a quedar pendiente y tú
            decides si la cobras otra vez o cancelas el pedido.
          </p>
        )}
        {error && <p className="texto-error" role="alert">{error}</p>}
        <div className="dialogo-botones">
          <button type="button" className="boton-secundario" onClick={() => cerrar(false)}>Volver</button>
          <button className="boton-principal" disabled={enviando}>{enviando ? "Un momento…" : `Registrar ${pesos(monto.replace(/,/g, "") || 0)}`}</button>
        </div>
      </form>
    </dialog>
  );
}
