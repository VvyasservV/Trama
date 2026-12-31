import { lazy, Suspense, useEffect, useState } from "react";
import { api, type Config } from "./api";
import Cliente from "./Cliente";
import Demostracion from "./Demostracion";
import Inicio from "./Inicio";
import Negocio from "./Negocio";
import Privacidad from "./Privacidad";

const Previa = lazy(() => import("./marca/Previa"));

function rutaActual() {
  return window.location.hash.replace(/^#\/?/, "");
}

export default function App() {
  const [ruta, setRuta] = useState(rutaActual());
  const [config, setConfig] = useState<Config | null>(null);
  const [despertando, setDespertando] = useState(false);
  const [intento, setIntento] = useState(0);

  useEffect(() => {
    const alCambiar = () => {
      setRuta(rutaActual());
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", alCambiar);
    return () => window.removeEventListener("hashchange", alCambiar);
  }, []);

  // El servidor gratuito se duerme sin visitas y tarda en contestar la primera
  useEffect(() => {
    let vivo = true;
    let reloj: ReturnType<typeof setTimeout> | undefined;
    const lento = setTimeout(() => setDespertando(true), 4000);
    const pedir = async (n: number) => {
      try {
        const c = await api.config();
        if (vivo) setConfig(c);
        clearTimeout(lento);
      } catch {
        if (!vivo) return;
        setDespertando(true);
        reloj = setTimeout(() => pedir(n + 1), Math.min(1000 * 2 ** n, 10_000));
      }
    };
    pedir(0);
    return () => {
      vivo = false;
      clearTimeout(lento);
      clearTimeout(reloj);
    };
  }, [intento]);

  let pagina;
  if (!config) {
    pagina = despertando ? (
      <section className="tarjeta">
        <p role="status">Despertando el servidor… Puede tardar hasta un minuto. Esta página se abre sola; si no, revisa tu internet.</p>
        <button className="boton-secundario" onClick={() => setIntento((i) => i + 1)}>Reintentar ahora</button>
      </section>
    ) : <p className="cargando">Cargando…</p>;
  }
  else if (ruta.startsWith("p/")) pagina = <Cliente key={ruta} token={ruta.slice(2)} config={config} />;
  else if (ruta === "demostracion") pagina = <Demostracion config={config} />;
  else if (ruta === "previa") pagina = <Suspense fallback={null}><Previa config={config} /></Suspense>;
  else if (ruta.startsWith("negocio")) pagina = <Negocio config={config} ruta={ruta} />;
  else if (ruta === "privacidad") pagina = <Privacidad contacto={config.contacto_privacidad} />;
  else pagina = <Inicio config={config} />;

  return (
    <div className="pagina">
      <header className="encabezado-sitio">
        <a href="#/" className="logo">
          <span className="logo-icono" aria-hidden="true">
            <svg viewBox="0 0 24 24" width="18" height="18"><path d="M3 6h18M3 12h18M3 18h18M8 3v18M16 3v18" stroke="currentColor" strokeWidth="2" fill="none" strokeLinecap="round" /></svg>
          </span>
          Trama
        </a>
        <nav>
          {/* Quien abre su pedido viene a pagar, no a administrar un negocio */}
          {!ruta.startsWith("p/") && <a href="#/negocio">Panel del negocio</a>}
          <a href="#/privacidad">Privacidad</a>
        </nav>
      </header>

      {config?.simulado && ruta !== "previa" && (
        <div className="aviso-simulado" role="status">
          Modo simulado: aquí no se cobra dinero real. En producción cada cobro se hace con CoDi a través de la API de pey.
        </div>
      )}

      <main key={ruta.split("/")[0]} className="entrada">{pagina}</main>

      <footer className="pie">
        <p>
          Pagos con CoDi® procesados a través de la API de pey; el dinero va directo a la cuenta del negocio. CoDi® es
          una marca de Banco de México. Este proyecto no es un producto oficial de pey ni de Banco de México.
        </p>
        {(ruta.startsWith("p/") || ruta === "previa") && <p>Este cobro usa <a href="#/">Trama</a>. <a href="#/privacidad">Aviso de privacidad</a></p>}
      </footer>
    </div>
  );
}
