import { useState } from "react";
import type { Config } from "./api";
import Cliente from "./Cliente";
import LISTOS from "./marca/estilos.json";
import { conEstilo, MARCA_BASE, type Parcial } from "./marca/tema";
import { crearServidorDemo } from "./servidorDemo";

const MUESTRAS = ["Taller de madera", "Florería", "Joyería", "Fiestas y eventos", "Estudio digital"].map((n) => LISTOS.find((l) => l.nombre === n)!);

/** La página de pago de verdad, con un servidor de mentira que vive en el navegador. */
export default function Demostracion({ config }: { config: Config }) {
  const nueva = (n: number) => ({ n, servidor: crearServidorDemo(config.negocio, config.expiracion_seg) });
  const [demo, setDemo] = useState(() => nueva(0));
  const [estilo, setEstilo] = useState<string | null>(null);
  const listo = MUESTRAS.find((l) => l.nombre === estilo);
  return (
    <>
      <Cliente key={demo.n} token="demostracion" config={config} demostracion={demo.servidor}
        marca={listo ? conEstilo(MARCA_BASE, listo.marca as Parcial) : null} />
      <section className="tarjeta" aria-labelledby="estilos-demo">
        <h2 id="estilos-demo">Cada negocio le da su estilo</h2>
        <p>Prueba algunos. En tu panel cambias colores, letras, logo, fondo y animaciones.</p>
        <div className="plantillas" role="group" aria-labelledby="estilos-demo">
          {[null, ...MUESTRAS.map((l) => l.nombre)].map((n) => (
            <button key={n ?? "trama"} type="button" className={`chip${estilo === n ? " activo" : ""}`} aria-pressed={estilo === n}
              onClick={() => { setEstilo(n); window.scrollTo(0, 0); }}>{n ?? "Trama"}</button>
          ))}
        </div>
      </section>
      <section className="tarjeta" aria-labelledby="cierre-demo">
        <h2 id="cierre-demo">¿Quieres cobrar así?</h2>
        <p>Tu cliente ve esta misma página al abrir el enlace que le mandas. No necesita cuenta ni código.</p>
        <div className="hero-acciones">
          <a className="boton-secundario" href="#/negocio/registro">Registrar mi negocio</a>
          <button className="enlace" onClick={() => { setDemo((d) => nueva(d.n + 1)); window.scrollTo(0, 0); }}>Empezar de nuevo</button>
        </div>
      </section>
    </>
  );
}
