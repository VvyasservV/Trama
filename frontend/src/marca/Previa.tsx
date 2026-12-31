import { useEffect, useMemo, useState } from "react";
import type { Config } from "../api";
import Cliente from "../Cliente";
import { crearServidorDemo } from "../servidorDemo";
import { Bienvenida, Espera, Festejo, Fondo, useMarca } from "./piezas";
import type { Marca } from "./tema";

export type Vista = "pagina" | "qr" | "festejo" | "carga" | "bienvenida";
export type Orden = { tipo: "previa"; marca: Marca; negocio: string; vista: Vista; toma: number };

/** Lo que se ve dentro del celular del editor: la página de pago de verdad, con cobros de mentira. */
export default function Previa({ config }: { config: Config }) {
  const [orden, setOrden] = useState<Orden | null>(null);
  useEffect(() => {
    const oir = (e: MessageEvent) => {
      if (e.origin === window.location.origin && e.source === window.parent && e.data?.tipo === "previa") setOrden(e.data);
    };
    window.addEventListener("message", oir);
    window.parent.postMessage({ tipo: "previa-lista" }, window.location.origin);
    return () => window.removeEventListener("message", oir);
  }, []);
  useMarca(orden?.marca ?? null);
  const { vista, toma, negocio, marca } = orden ?? {};
  const servidor = useMemo(() => crearServidorDemo(negocio ?? "", config.expiracion_seg, vista === "qr" ? "qr" : vista === "festejo" ? "pago" : undefined),
    [toma, vista, negocio, config.expiracion_seg]);
  if (!marca || !negocio) return null;
  if (vista === "carga") {
    return (
      <>
        <Fondo marca={marca} />
        <Espera marca={marca} texto="Cargando tu pedido…" />
        <div className="cobro"><div className="qr"><div className="hueso hueso-qr" /></div><p className="instruccion">Generando tu código QR…</p></div>
      </>
    );
  }
  return (
    <>
      {vista === "bienvenida" && <Bienvenida key={toma} marca={marca} negocio={negocio} />}
      {vista === "festejo" && <Festejo key={toma} marca={marca} />}
      <Cliente key={`${vista}-${toma}`} token="previa" config={config} demostracion={servidor} marca={marca} />
    </>
  );
}
