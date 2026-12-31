import { useEffect, useState } from "react";
import "./adornos.css";
import type { Marca } from "./tema";

const css = (v: Record<string, string | number>) => v as React.CSSProperties;

/** Logo, imagen o texto tenue detrás de todo. Va en piezas sueltas para poder girarlas y separarlas. */
function MarcaDeAgua({ marca }: { marca: Marca }) {
  const a = marca.marca_agua;
  const url = a.tipo === "logo" ? marca.logo_url : a.tipo === "imagen" ? a.imagen_url : null;
  const texto = a.tipo === "texto" ? a.texto.trim() : "";
  if (!url && !texto) return null;
  const paso = Math.max(70, a.tamano * 1.4);
  const caben = Math.ceil((window.innerWidth * 1.6) / paso) * Math.ceil((window.innerHeight * 1.6) / paso);
  return (
    <div className={`agua agua-${a.acomodo}`} style={css({ opacity: a.opacidad / 100, "--paso": `${paso}px`, "--tam": `${a.tamano}px`, "--giro": `${a.giro}deg`, "--largo": Math.max(4, texto.length) })}>
      {Array.from({ length: a.acomodo === "mosaico" ? Math.min(400, caben) : 1 }, (_, i) => (
        <i key={i} style={url ? { backgroundImage: `url("${url}")` } : undefined}>{texto}</i>
      ))}
    </div>
  );
}

export function Fondo({ marca }: { marca: Marca }) {
  const f = marca.fondo, vivo = marca.animaciones.fondo;
  return (
    <div className="fondo-marca" aria-hidden="true">
      {f.imagen_url && <div className="fondo-imagen" style={{ backgroundImage: `url("${f.imagen_url}")`, filter: f.desenfoque ? `blur(${f.desenfoque}px)` : undefined }} />}
      {f.imagen_url && <div className="fondo-velo" style={{ opacity: f.velo / 100 }} />}
      {f.degradado !== "ninguno" && <div className={`fondo-degradado degradado-${f.degradado}`} />}
      {f.patron !== "ninguno" && <div className={`fondo-patron patron-${f.patron}`} />}
      {vivo === "degradado_vivo" && <div className="fondo-vivo" />}
      <MarcaDeAgua marca={marca} />
      {["burbujas", "destellos", "petalos", "emoji"].includes(vivo) && (
        <div className={`fondo-particulas ${vivo}`}>
          {Array.from({ length: 14 }, (_, i) => (
            <i key={i} style={css({ left: `${(i * 37) % 100}%`, "--s": `${18 + ((i * 13) % 50)}px`, animationDuration: `calc(${10 + ((i * 7) % 12)}s * var(--vel, 1))`, animationDelay: `-${(i * 11) % 9}s` })}>
              {vivo === "emoji" && (marca.animaciones.emoji_fondo || "✨")}
            </i>
          ))}
        </div>
      )}
    </div>
  );
}

/** Un festejo de unos segundos cuando llega un pago. No recibe toques ni lo lee el lector de pantalla. */
export function Festejo({ marca }: { marca: Marca }) {
  const [visible, setVisible] = useState(true);
  useEffect(() => {
    const t = setTimeout(() => setVisible(false), 4200);
    return () => clearTimeout(t);
  }, []);
  const { festejo, emoji_festejo } = marca.animaciones;
  if (!visible || festejo === "ninguna") return null;
  const tipo = festejo === "logo" && !marca.logo_url ? "confeti" : festejo;
  const colores = [marca.colores.acento, marca.colores.secundario ?? marca.colores.tinta, "#F2B705", "#2F7D4F"];
  return (
    <div className={`festejo ${tipo}`} aria-hidden="true">
      {Array.from({ length: tipo === "chispas" ? 26 : 40 }, (_, i) => {
        const estilo = css({ left: `${(i * 53) % 100}%`, animationDelay: `${((i * 37) % 100) / 100}s`, "--giro": `${((i * 97) % 720) - 360}deg`, "--deriva": `${((i * 29) % 80) - 40}px` });
        if (tipo === "emoji") return <span key={i} style={estilo}>{emoji_festejo || "🎉"}</span>;
        if (tipo === "logo") return <img key={i} src={marca.logo_url!} alt="" style={estilo} />;
        return <i key={i} style={{ ...estilo, background: colores[i % colores.length] }} />;
      })}
    </div>
  );
}
