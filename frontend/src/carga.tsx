import { useCallback, useEffect, useRef, useState } from "react";
import type { ApiError } from "./api";

/** Milisegundos entre consultas; puede depender de cuánto lleva esperando. */
type Espera = number | ((transcurrido: number) => number);

/**
 * Repite `consultar` mientras `espera` no sea null. Con la pestaña oculta no consulta, y al volver consulta enseguida.
 * La cuenta de lo transcurrido empieza de nuevo cuando cambia `clave`.
 */
export function useSondeo(consultar: () => Promise<unknown>, espera: Espera | null, clave?: unknown) {
  const ultimo = useRef({ consultar, espera });
  ultimo.current = { consultar, espera };
  const activo = espera !== null;
  useEffect(() => {
    if (!activo) return;
    const inicio = Date.now();
    let vivo = true;
    let reloj: ReturnType<typeof setTimeout> | undefined;
    const programar = () => {
      clearTimeout(reloj);
      const e = ultimo.current.espera;
      if (!vivo || document.hidden || e === null) return;
      reloj = setTimeout(correr, typeof e === "number" ? e : e(Date.now() - inicio));
    };
    const correr = async () => {
      await ultimo.current.consultar();
      programar();
    };
    const alCambiar = () => {
      clearTimeout(reloj);
      if (!document.hidden) correr();
    };
    programar();
    document.addEventListener("visibilitychange", alCambiar);
    return () => {
      vivo = false;
      clearTimeout(reloj);
      document.removeEventListener("visibilitychange", alCambiar);
    };
  }, [activo, clave]);
}

export interface Carga<T> {
  datos: T | null;
  error: ApiError | null;
  recargar: () => Promise<void>;
  poner: (datos: T) => void;
}

/** Pide datos al montar. `cada` dice cada cuánto actualizarlos según lo que llegó; null es no volver a pedirlos. */
export function useCarga<T>(pedir: () => Promise<T>, cada: (datos: T) => number | null = () => null): Carga<T> {
  const [datos, setDatos] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const turno = useRef(0); // una respuesta vieja no debe pisar a una más nueva
  const recargar = useCallback(async () => {
    const mio = ++turno.current;
    try {
      const nuevos = await pedir();
      if (mio !== turno.current) return;
      setDatos(nuevos);
      setError(null);
    } catch (e) {
      if (mio === turno.current) setError(e as ApiError);
    }
  }, [pedir]);
  const poner = useCallback((nuevos: T) => {
    turno.current++;
    setDatos(nuevos);
    setError(null);
  }, []);
  useEffect(() => {
    recargar();
    return () => { turno.current++; };
  }, [recargar]);
  useSondeo(recargar, datos === null || error?.status === 401 ? null : cada(datos));
  return { datos, error, recargar, poner };
}

/** Lo que se muestra mientras no hay datos, o cuando no se pudieron actualizar. */
export function EstadoCarga({ carga, texto = "Cargando…" }: { carga: Omit<Carga<unknown>, "poner">; texto?: string }) {
  if (!carga.error) return carga.datos === null ? <p className="cargando">{texto}</p> : null;
  return (
    <div className="tarjeta error" role="alert">
      <p>{carga.datos === null ? carga.error.message : `No se pudo actualizar: ${carga.error.message}`}</p>
      {carga.error.status !== 404 && <button className="boton-secundario" onClick={carga.recargar}>Reintentar</button>}
    </div>
  );
}
