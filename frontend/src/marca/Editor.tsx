import { useCallback, useEffect, useRef, useState } from "react";
import { almacen, api } from "../api";
import { EstadoCarga, useCarga } from "../carga";
import "./editor.css";
import LISTOS from "./estilos.json";
import { familia, PARA_LEER, TODAS, useLetras } from "./letras";
import CATALOGO from "./opciones.json";
import { coloresDeImagen, comprimir, legible, paletaDe } from "./paleta";
import type { Orden, Vista } from "./Previa";
import { conEstilo, juntar, MARCA_BASE, noSeLee, type Colores, type Marca, type Parcial } from "./tema";

const VISTAS: [Vista, string][] = [["pagina", "Página"], ["qr", "QR"], ["festejo", "Pago recibido"], ["carga", "Carga"], ["bienvenida", "Bienvenida"]];
const SECCIONES: [string, string][] = [
  ["estilos", "Estilos listos"], ["logo", "Logo y foto"], ["colores", "Colores"], ["letra", "Letra"], ["recuadros", "Recuadros"],
  ["pasos", "Etapas y avance"], ["botones", "Botones"], ["qr", "Código QR"], ["fondo", "Fondo"], ["agua", "Marca de agua"],
  ["animaciones", "Animaciones"], ["carga", "Carga y bienvenida"], ["textos", "Textos"],
];
type Campo = { titulo: string; seccion: string; vista?: Vista; opciones: Record<string, string> };
type Grupo = "general" | "estilo" | "animaciones" | "fondo" | "marca_agua";
const CAMPOS = Object.entries(CATALOGO as unknown as Record<Grupo, Record<string, Campo>>)
  .flatMap(([grupo, campos]) => Object.entries(campos).map(([clave, campo]) => ({ grupo: grupo as Grupo, clave, ...campo })));
const COLORES: [keyof Colores, string, boolean?][] = [
  ["acento", "Tu color y botones"], ["sobre_acento", "Texto del botón"], ["fondo", "Fondo"], ["superficie", "Recuadros"], ["tinta", "Texto"],
  ["titulos", "Títulos", true], ["secundario", "Segundo color", true],
];

/** Qué opciones no tienen caso todavía: la forma de un logo que no hay, por ejemplo. */
const sobra = (m: Marca, { grupo, clave }: { grupo: Grupo; clave: string }) =>
  (clave.startsWith("logo_") && !m.logo_url) || (clave.startsWith("foto_") && !m.foto_url)
  || (clave === "foto_marco" && ["boleto", "ola"].includes(m.estilo.foto_forma)) // el recorte se comería el marco
  || (clave === "patron_color" && m.fondo.patron === "ninguno") || (grupo === "marca_agua" && clave === "acomodo" && m.marca_agua.tipo === "ninguna");

export default function Editor({ token, negocio }: { token: string; negocio: string }) {
  const carga = useCarga(useCallback(() => api.neg.get<Marca>("marca", token), [token]));
  if (!carga.datos) return <EstadoCarga carga={carga} />;
  return <Mesa token={token} negocio={negocio} guardado={carga.datos} poner={carga.poner} />;
}

function Mesa({ token, negocio, guardado, poner }: { token: string; negocio: string; guardado: Marca; poner: (m: Marca) => void }) {
  const BORRADOR = `trama_diseno:${negocio}`;
  const [m, setM] = useState<Marca>(() => {
    try {
      return juntar(guardado, JSON.parse(almacen.leer(BORRADOR) ?? "{}"));
    } catch {
      return guardado;
    }
  });
  const [seccion, setSeccion] = useState("estilos");
  const [ver, setVer] = useState<{ vista: Vista; toma: number }>({ vista: "pagina", toma: 0 });
  const [mensaje, setMensaje] = useState<{ texto: string; mal?: boolean } | null>(null);
  const [guardando, setGuardando] = useState(false);
  useLetras(TODAS); // aquí se comparan todas

  const cambiado = JSON.stringify(m) !== JSON.stringify(guardado);
  // Cambiar de pestaña no debe borrar lo que se estaba diseñando
  useEffect(() => almacen.guardar(BORRADOR, cambiado ? JSON.stringify(m) : null), [BORRADOR, m, cambiado]);

  const cambiar = (cambio: Parcial, vista?: Vista) => {
    setMensaje(null);
    setM((x) => juntar(x, cambio));
    // Repite la vista desde el principio para que se note la animación que se acaba de elegir
    if (vista) setVer((v) => ({ vista, toma: v.toma + 1 }));
  };
  const intentar = async (f: () => Promise<string | void>) => {
    setMensaje(null);
    try {
      const texto = await f();
      if (texto) setMensaje({ texto });
    } catch (e) {
      setMensaje({ texto: (e as Error).message, mal: true });
    }
  };
  const guardar = () => intentar(async () => {
    setGuardando(true);
    try {
      const nueva = await api.neg.put<Marca>("marca", token, m);
      setM(nueva);
      poner(nueva);
      return "Listo: tus clientes ya ven tu diseño.";
    } finally {
      setGuardando(false);
    }
  });
  const volverAlDeTrama = () => intentar(async () => {
    if (!window.confirm("Se quita tu diseño y tus clientes vuelven a ver el de Trama. ¿Continuar?")) return;
    await api.neg.quitar("marca", token);
    setM(MARCA_BASE);
    poner(MARCA_BASE);
    return "Listo: tu página volvió al diseño de Trama.";
  });
  const colorear = (oscura: boolean) => intentar(async () => {
    const [uno, dos] = await coloresDeImagen(m.logo_url!);
    if (!uno) throw new Error("Tu logo no tiene colores vivos. Elígelos en Colores.");
    cambiar({ colores: paletaDe(uno, dos, oscura) }, "pagina");
  });

  const deslizador = (texto: string, grupo: "letra" | "fondo" | "marca_agua", clave: string, min: number, max: number, unidad = "%") => {
    const valor = (m[grupo] as unknown as Record<string, number>)[clave];
    return (
      <label key={clave} className="deslizador">{texto} <span className="gris">{valor}{unidad}</span>
        <input type="range" min={min} max={max} value={valor} onChange={(e) => cambiar({ [grupo]: { [clave]: Number(e.target.value) } })} />
      </label>
    );
  };
  const texto = (titulo: string, grupo: "textos" | "marca_agua" | "animaciones", clave: string, largo: number) => (
    <label key={clave} className="campo ancho">{titulo}
      <input value={(m[grupo] as unknown as Record<string, string>)[clave]} maxLength={largo} onChange={(e) => cambiar({ [grupo]: { [clave]: e.target.value } })} />
    </label>
  );
  const imagen = (titulo: string, ayuda: string, url: string | null, lado: number, poner: (url: string | null) => Parcial) => (
    <CampoImagen titulo={titulo} ayuda={ayuda} url={url} quitar={() => cambiar(poner(null))}
      subir={(f) => intentar(async () => { cambiar(poner((await api.neg.imagen(token, await comprimir(f, lado))).url), "pagina"); })} />
  );
  const problemas = noSeLee(m.colores);

  return (
    <div className="diseno">
      <div className="diseno-controles">
        <nav className="plantillas" aria-label="Qué quieres cambiar">
          {SECCIONES.map(([v, n]) => (
            <button key={v} type="button" className={`chip${seccion === v ? " activo" : ""}`} aria-current={seccion === v || undefined} onClick={() => setSeccion(v)}>{n}</button>
          ))}
        </nav>
        <section className="tarjeta diseno-seccion">
          <h2>{SECCIONES.find(([v]) => v === seccion)![1]}</h2>

          {seccion === "estilos" && (
            <>
              <p className="gris">Un toque cambia todo el aspecto. Tu logo, tus fotos y tus textos se quedan. Después ajusta lo que quieras.</p>
              <div className="estilos-listos">
                {LISTOS.map(({ nombre, marca }) => (
                  <button key={nombre} type="button" style={{ background: marca.colores.fondo, color: marca.colores.tinta }}
                    onClick={() => { setMensaje(null); setM((x) => conEstilo(x, marca as Parcial)); setVer((v) => ({ vista: "pagina", toma: v.toma + 1 })); }}>
                    <span aria-hidden="true" style={{ fontFamily: familia(marca.letra.titulos) }}>Aa</span>
                    <span className="muestras" aria-hidden="true">{[marca.colores.superficie, marca.colores.acento, marca.colores.secundario].map((c, i) => <i key={i} style={{ background: c }} />)}</span>
                    {nombre}
                  </button>
                ))}
              </div>
            </>
          )}

          {seccion === "logo" && (
            <>
              {imagen("Logo", "Un PNG con fondo transparente se ve mejor.", m.logo_url, 600, (logo_url) => ({ logo_url }))}
              {m.logo_url && (
                <div role="group" aria-label="Usar los colores de mi logo" className="opcion">
                  <strong>Usar los colores de mi logo</strong>
                  <div className="plantillas">
                    <button type="button" className="chip" onClick={() => colorear(false)}>Versión clara</button>
                    <button type="button" className="chip" onClick={() => colorear(true)}>Versión oscura</button>
                  </div>
                </div>
              )}
              {imagen("Foto", "Tu taller, tu equipo o tu mejor trabajo. Sale arriba de la página.", m.foto_url, 1400, (foto_url) => ({ foto_url }))}
            </>
          )}

          {seccion === "colores" && (
            <>
              <p className="gris">El verde del dinero recibido no cambia, para que siempre se reconozca. Los tonos que no se lean se ajustan solos.</p>
              <div className="colores">
                {COLORES.map(([k, nombre, opcional]) => (
                  <label key={k} className="color">
                    <input type="color" value={m.colores[k] ?? (k === "titulos" ? m.colores.tinta : m.colores.acento)} onChange={(e) => cambiar({ colores: { [k]: e.target.value.toUpperCase() } })} />
                    <span>{nombre}<small>{m.colores[k] ?? "Automático"}</small></span>
                    {opcional && m.colores[k] && <button type="button" className="enlace" aria-label={`${nombre} en automático`} onClick={() => cambiar({ colores: { [k]: null } })}>Auto</button>}
                  </label>
                ))}
              </div>
            </>
          )}
          {problemas.length > 0 && (
            <div className="nota" role="status">
              {problemas.map((p) => <div key={p}>{p}</div>)}
              <button type="button" className="enlace" onClick={() => cambiar({ colores: legible(m.colores) })}>Arreglar para que se lea</button>
            </div>
          )}

          {seccion === "letra" && (
            <>
              {([["Letra de los títulos", "titulos", TODAS], ["Letra del texto", "texto", PARA_LEER]] as const).map(([titulo, clave, letras]) => (
                <div key={clave} role="group" aria-label={titulo} className="opcion">
                  <strong>{titulo}</strong>
                  <div className="plantillas">
                    {letras.map((l) => (
                      <button key={l} type="button" className={`chip${m.letra[clave] === l ? " activo" : ""}`} aria-pressed={m.letra[clave] === l} style={{ fontFamily: familia(l) }}
                        onClick={() => cambiar({ letra: { [clave]: l } })}>{l}</button>
                    ))}
                  </div>
                </div>
              ))}
              {deslizador("Tamaño de los títulos", "letra", "tamano_titulos", 70, 140)}
              {deslizador("Espacio entre letras", "letra", "espacio_titulos", -5, 20, "")}
              {deslizador("Tamaño del texto", "letra", "tamano_texto", 90, 125)}
              <Casilla texto="Títulos en mayúsculas" valor={m.letra.mayusculas} cambiar={(mayusculas) => cambiar({ letra: { mayusculas } })} />
            </>
          )}

          {seccion === "fondo" && (
            <>
              {imagen("Foto de fondo", "Queda detrás de todo, con un velo de tu color de fondo para que se lea.", m.fondo.imagen_url, 1400, (imagen_url) => ({ fondo: { imagen_url } }))}
              {m.fondo.imagen_url && <>{deslizador("Velo sobre la foto", "fondo", "velo", 0, 100)}{deslizador("Desenfoque", "fondo", "desenfoque", 0, 24, " px")}</>}
              {m.fondo.imagen_url && m.fondo.velo < 50 && <p className="nota">Con un velo tan bajo, la foto puede tapar el texto.</p>}
            </>
          )}

          {CAMPOS.filter((c) => c.seccion === seccion && !sobra(m, c)).map((c) => {
            const valor = c.grupo === "general" ? m.radio : (m[c.grupo] as unknown as Record<string, string>)[c.clave];
            const elegir = (v: string) => {
              const cambio: Parcial = c.grupo === "general" ? { radio: v } : { [c.grupo]: { [c.clave]: v } };
              if (c.clave === "tipo" && v === "texto" && !m.marca_agua.texto) cambio.marca_agua = { tipo: v, texto: negocio.slice(0, 40) };
              cambiar(cambio, c.vista ?? "pagina");
            };
            return (
              <div key={c.grupo + c.clave} role="group" aria-label={c.titulo} className="opcion">
                <strong>{c.titulo}</strong>
                <div className="plantillas">
                  {Object.entries(c.opciones).map(([v, n]) => (
                    <button key={v} type="button" className={`chip${valor === v ? " activo" : ""}`} aria-pressed={valor === v} onClick={() => elegir(v)}>{n}</button>
                  ))}
                </div>
              </div>
            );
          })}

          {seccion === "qr" && <p className="gris">El código siempre va negro sobre blanco y sin nada encima, para que cualquier banco lo pueda leer.</p>}
          {seccion === "pasos" && <Casilla texto="Mostrar el historial del pedido" valor={m.mostrar_historial} cambiar={(mostrar_historial) => cambiar({ mostrar_historial })} />}
          {seccion === "fondo" && m.fondo.patron !== "ninguno" && <>{deslizador("Qué tanto se nota", "fondo", "patron_fuerza", 10, 100)}{deslizador("Tamaño del dibujo", "fondo", "patron_tamano", 50, 300)}</>}
          {seccion === "agua" && m.marca_agua.tipo !== "ninguna" && (
            <>
              {m.marca_agua.tipo === "logo" && !m.logo_url && <p className="nota">Primero sube tu logo en «Logo y foto».</p>}
              {m.marca_agua.tipo === "imagen" && imagen("Imagen", "Un dibujo o sello en PNG con fondo transparente.", m.marca_agua.imagen_url, 600, (imagen_url) => ({ marca_agua: { imagen_url } }))}
              {m.marca_agua.tipo === "texto" && texto("Texto", "marca_agua", "texto", 40)}
              {deslizador("Qué tanto se nota", "marca_agua", "opacidad", 2, 25)}
              {deslizador("Tamaño", "marca_agua", "tamano", 40, 320, " px")}
              {deslizador("Giro", "marca_agua", "giro", -90, 90, "°")}
            </>
          )}
          {seccion === "animaciones" && (
            <>
              {m.animaciones.fondo === "emoji" && texto("Emoji del fondo", "animaciones", "emoji_fondo", 8)}
              {m.animaciones.festejo === "emoji" && texto("Emoji del festejo", "animaciones", "emoji_festejo", 8)}
              <p className="gris">Si tu cliente activó «reducir movimiento» en su celular, las animaciones se apagan.</p>
            </>
          )}
          {seccion === "textos" && (
            <>
              {texto("Debajo del nombre de tu negocio", "textos", "saludo", 80)}
              {texto("Cuando termina de pagar", "textos", "gracias", 80)}
              {texto("Al final de la página (horario, redes, teléfono)", "textos", "pie", 160)}
            </>
          )}
        </section>
        <div className="diseno-guardar">
          <button type="button" className="boton-secundario diseno-ver" onClick={() => document.querySelector(".diseno-previa")?.scrollIntoView()}>Ver cómo queda</button>
          <button type="button" className="boton-secundario" disabled={!cambiado} onClick={() => { setMensaje(null); setM(guardado); }}>Deshacer</button>
          <button type="button" className="boton-principal" disabled={!cambiado || guardando} onClick={guardar}>{guardando ? "Guardando…" : "Guardar diseño"}</button>
          <p className={mensaje?.mal ? "texto-error" : "texto-aviso"} role={mensaje?.mal ? "alert" : "status"}>{mensaje?.texto}</p>
        </div>
        <button type="button" className="enlace peligro" onClick={volverAlDeTrama}>Volver al diseño de Trama</button>
      </div>
      <Celular marca={m} negocio={negocio} ver={ver} cambiar={(vista) => setVer((v) => ({ vista, toma: v.toma + 1 }))} />
    </div>
  );
}

function Casilla({ texto, valor, cambiar }: { texto: string; valor: boolean; cambiar: (v: boolean) => void }) {
  return <label className="casilla"><input type="checkbox" checked={valor} onChange={(e) => cambiar(e.target.checked)} /> {texto}</label>;
}

function CampoImagen({ titulo, ayuda, url, subir, quitar }: { titulo: string; ayuda: string; url: string | null; subir: (f: File) => Promise<void>; quitar: () => void }) {
  const [subiendo, setSubiendo] = useState(false);
  return (
    <div className="campo-imagen">
      <div className="miniatura" style={url ? { backgroundImage: `url("${url}")` } : undefined}>{!url && "Sin imagen"}</div>
      <div>
        <strong>{titulo}</strong>
        <p className="gris">{ayuda}</p>
        <label className="chip">{subiendo ? "Subiendo…" : url ? "Cambiar" : "Subir imagen"}
          <input type="file" className="solo-lector" aria-label={`Subir ${titulo.toLowerCase()}`} accept="image/*" disabled={subiendo} onChange={async (e) => {
            const archivo = e.target.files?.[0];
            e.target.value = "";
            if (!archivo) return;
            setSubiendo(true);
            await subir(archivo);
            setSubiendo(false);
          }} />
        </label>
        {url && <button type="button" className="enlace" aria-label={`Quitar ${titulo.toLowerCase()}`} onClick={quitar}>Quitar</button>}
      </div>
    </div>
  );
}

/** La página de pago real en un marco del tamaño de un celular. */
function Celular({ marca, negocio, ver, cambiar }: { marca: Marca; negocio: string; ver: { vista: Vista; toma: number }; cambiar: (v: Vista) => void }) {
  const marco = useRef<HTMLIFrameElement>(null);
  const orden: Orden = { tipo: "previa", marca, negocio, ...ver };
  const ultima = useRef(orden);
  ultima.current = orden;
  const mandar = () => marco.current?.contentWindow?.postMessage(ultima.current, window.location.origin);
  useEffect(mandar, [marca, negocio, ver]);
  useEffect(() => {
    const oir = (e: MessageEvent) => {
      if (e.origin === window.location.origin && e.source === marco.current?.contentWindow && e.data?.tipo === "previa-lista") mandar();
    };
    window.addEventListener("message", oir);
    return () => window.removeEventListener("message", oir);
  }, []);
  return (
    <div className="diseno-previa">
      <p className="gris">Así la ven tus clientes. Puedes tocarla: aquí no se cobra.</p>
      <div className="plantillas" role="group" aria-label="Qué ver en el celular">
        {VISTAS.map(([v, n]) => <button key={v} type="button" className={`chip${ver.vista === v ? " activo" : ""}`} aria-pressed={ver.vista === v} onClick={() => cambiar(v)}>{n}</button>)}
      </div>
      <div className="celular"><iframe ref={marco} src="/#/previa" title="Vista previa de tu página de pago" /></div>
    </div>
  );
}
