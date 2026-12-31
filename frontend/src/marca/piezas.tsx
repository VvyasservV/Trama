import { lazy, Suspense, useLayoutEffect, useState } from "react";
import { createPortal } from "react-dom";
import { almacen } from "../api";
import "./esencia.css";
import { aplicarMarca, type Marca } from "./tema";

/** Viste la página mientras quien la usa esté en pantalla. */
export function useMarca(marca: Marca | null) {
  const clave = marca && JSON.stringify(marca); // cada respuesta del servidor trae un objeto nuevo
  useLayoutEffect(() => (clave ? aplicarMarca(JSON.parse(clave)) : undefined), [clave]);
}

/* Lo que cubre la pantalla va directo en <body>: dentro de algo que se anima, "fixed" mide a ese algo y no a la pantalla. */

/** Adornos que llegan aparte. Si no se pueden bajar, la página sigue sin ellos. */
const adorno = (cual: "Fondo" | "Festejo") => {
  const Pieza = lazy(() => import("./adornos").then((m) => ({ default: m[cual] }), () => ({ default: () => null })));
  return ({ marca }: { marca: Marca }) => createPortal(<Suspense fallback={null}><Pieza marca={marca} /></Suspense>, document.body);
};
const FondoTarde = adorno("Fondo");
const FestejoTarde = adorno("Festejo");
export const Fondo = ({ marca: m }: { marca: Marca }) =>
  m.fondo.imagen_url || m.fondo.patron !== "ninguno" || m.fondo.degradado !== "ninguno" || m.marca_agua.tipo !== "ninguna" || m.animaciones.fondo !== "ninguna"
    ? <FondoTarde marca={m} /> : null;
export const Festejo = ({ marca: m }: { marca: Marca }) => (m.animaciones.festejo === "ninguna" ? null : <FestejoTarde marca={m} />);

/** Quién cobra. El nombre del negocio se ve siempre: es lo que el cliente revisa antes de pagar. */
export function Encabezado({ marca, negocio }: { marca: Marca; negocio: string }) {
  return (
    <header className="marca-encabezado">
      {marca.foto_url && <div className="marca-marco"><img className="marca-foto" src={marca.foto_url} alt="" /></div>}
      <div className="marca-nombre">
        {marca.logo_url && <img className="marca-logo" src={marca.logo_url} alt="" />}
        <div>
          <strong className="marca-titulo">{negocio}</strong>
          {marca.textos.saludo && <span>{marca.textos.saludo}</span>}
        </div>
      </div>
    </header>
  );
}

export function Bienvenida({ marca, negocio, visita }: { marca: Marca; negocio: string; visita?: string }) {
  const [sale] = useState(() => marca.estilo.bienvenida !== "ninguna" && !(visita && almacen.leer(`trama_saludo:${visita}`)));
  useLayoutEffect(() => { if (visita) almacen.guardar(`trama_saludo:${visita}`, "1"); }, [visita]);
  if (!sale) return null;
  return createPortal(
    <div className="bienvenida" aria-hidden="true">
      {marca.logo_url ? <img src={marca.logo_url} alt="" /> : <span>{negocio}</span>}
    </div>, document.body);
}

/** La espera con el dibujo que eligió el negocio. */
export function Espera({ marca, texto }: { marca: Marca | null; texto: string }) {
  return (
    <div className="espera">
      {marca && marca.estilo.carga !== "texto" && (
        <div className="espera-dibujo" aria-hidden="true">
          {marca.estilo.carga === "logo" && marca.logo_url ? <img src={marca.logo_url} alt="" /> : <><i /><i /><i /></>}
        </div>
      )}
      <p className="cargando">{texto}</p>
    </div>
  );
}
