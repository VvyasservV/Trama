import { useState } from "react";
import { api, pesos, type Config } from "./api";

export default function Inicio({ config }: { config: Config }) {
  const [codigo, setCodigo] = useState("");
  const [cargando, setCargando] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const probar = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setCargando(true);
    try {
      const d = await api.demo(codigo);
      window.location.hash = `#/p/${d.token}`;
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setCargando(false);
    }
  };

  return (
    <>
      <section className="hero">
        <p className="eyebrow">Para talleres, fabricantes y servicios por encargo</p>
        <h1>Cobra tus pedidos por etapas, con CoDi</h1>
        <p className="subtitulo">
          Anticipo, avance y liquidación. Le mandas a tu cliente un enlace, paga cada etapa desde la app de su banco y
          el pedido avanza solo. Sin terminal, sin comisión por cobro y con los datos de cada complemento de pago listos
          para tu contador.
        </p>
      </section>

      <section className="linea-ejemplo" aria-label="Ejemplo de un pedido por etapas">
        {[
          ["Anticipo", "30%", "En producción"],
          ["Avance", "40%", "Lista para entregar"],
          ["Liquidación", "30%", "Entregado"],
        ].map(([n, p, s], i) => (
          <div key={n} className="paso-ejemplo">
            <span className="paso-num">{i + 1}</span>
            <strong>{n} · {p}</strong>
            <span>Pago con CoDi → “{s}”</span>
          </div>
        ))}
      </section>

      <div className="rejilla-2">
        {config.demo && (
          <form className="tarjeta demo" onSubmit={probar}>
            <h2>Pruébalo como cliente</h2>
            <p>
              Abre un pedido de muestra: una mesa de nogal de $12,000 en tres etapas. Para que la prueba no cueste, cada
              etapa se cobra en {pesos(config.precio_demo ?? "1")} con CoDi real y se avisa en pantalla.
            </p>
            <label className="campo">
              Código de prueba
              <input value={codigo} onChange={(e) => setCodigo(e.target.value)} autoComplete="off" required />
            </label>
            <button className="boton-principal" disabled={cargando || !codigo.trim()}>
              {cargando ? "Abriendo…" : "Abrir pedido de muestra"}
            </button>
            {error && <p className="texto-error" role="alert">{error}</p>}
          </form>
        )}
        <section className="tarjeta">
          <h2>¿Tienes un negocio?</h2>
          <ul className="incluye">
            <li>Crea el pedido y divídelo en las etapas que quieras.</li>
            <li>Comparte el enlace; tu cliente ve el avance y paga cuando toca.</li>
            <li>Etapas grandes se cobran en partes para respetar el tope de CoDi de cada banco.</li>
            <li>Sube la factura PPD y Trama calcula parcialidad y saldos de cada complemento de pago.</li>
            <li>Exporta todo a Excel para tu contador.</li>
          </ul>
          <a className="boton-secundario" href="#/negocio">Entrar al panel</a>
        </section>
      </div>
    </>
  );
}
