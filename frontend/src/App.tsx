import { useEffect, useState } from "react";
import { api, type Config } from "./api";
import Cliente from "./Cliente";
import Inicio from "./Inicio";
import Negocio from "./Negocio";
import Privacidad from "./Privacidad";

function rutaActual() {
  return window.location.hash.replace(/^#\/?/, "");
}

export default function App() {
  const [ruta, setRuta] = useState(rutaActual());
  const [config, setConfig] = useState<Config | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const alCambiar = () => {
      setRuta(rutaActual());
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", alCambiar);
    return () => window.removeEventListener("hashchange", alCambiar);
  }, []);

  useEffect(() => {
    api.config().then(setConfig).catch((e) => setError(e.message));
  }, []);

  let pagina;
  if (error) pagina = <div className="tarjeta error">No pude conectar con el servidor: {error}</div>;
  else if (!config) pagina = <p className="cargando">Cargando…</p>;
  else if (ruta.startsWith("p/")) pagina = <Cliente token={ruta.slice(2)} config={config} />;
  else if (ruta.startsWith("negocio")) pagina = <Negocio config={config} />;
  else if (ruta === "privacidad") pagina = <Privacidad />;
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
          <a href="#/negocio">Panel del negocio</a>
          <a href="#/privacidad">Privacidad</a>
        </nav>
      </header>

      {config?.simulado && (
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
      </footer>
    </div>
  );
}
