import { useState } from "react";
import type { Config } from "./api";
import Cliente from "./Cliente";
import { crearServidorDemo } from "./servidorDemo";

/** La página de pago de verdad, con un servidor de mentira que vive en el navegador. */
export default function Demostracion({ config }: { config: Config }) {
  const nueva = (n: number) => ({ n, servidor: crearServidorDemo(config.negocio, config.expiracion_seg) });
  const [demo, setDemo] = useState(() => nueva(0));
  return (
    <>
      <Cliente key={demo.n} token="demostracion" config={config} demostracion={demo.servidor} />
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
