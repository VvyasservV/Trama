import BASE from "./base.json";
import { legibleSobre, leer, luminancia, mezclar, seLee } from "./color";
import { bajarLetras, familia } from "./letras";

type Base = typeof BASE;
export type Colores = Omit<Base["colores"], "titulos" | "secundario"> & { titulos: string | null; secundario: string | null };
type ConImagen<T> = Omit<T, "imagen_url"> & { imagen_url: string | null };
export type Marca = Omit<Base, "colores" | "logo_url" | "foto_url" | "fondo" | "marca_agua"> & {
  colores: Colores;
  logo_url: string | null;
  foto_url: string | null;
  fondo: ConImagen<Base["fondo"]>;
  marca_agua: ConImagen<Base["marca_agua"]>;
};
export type Parcial = { [K in keyof Marca]?: Marca[K] extends object ? Partial<Marca[K]> : Marca[K] };

export const MARCA_BASE = BASE as Marca;
const GRUPOS = ["colores", "letra", "estilo", "fondo", "marca_agua", "animaciones", "textos"] as const;
/** `cambio` encima de `marca`, grupo por grupo. */
export function juntar(marca: Marca, cambio: Parcial): Marca {
  const r = { ...marca, ...cambio } as Marca;
  for (const g of GRUPOS) Object.assign(r, { [g]: { ...marca[g], ...cambio[g] } });
  return r;
}
/** Un estilo listo cambia todo el aspecto, pero respeta lo que es del negocio: imágenes, marca de agua y textos. */
export const conEstilo = (m: Marca, listo: Parcial): Marca => {
  const { imagen_url, velo, desenfoque } = m.fondo;
  return juntar({
    ...MARCA_BASE, logo_url: m.logo_url, foto_url: m.foto_url, marca_agua: m.marca_agua, textos: m.textos,
    mostrar_historial: m.mostrar_historial, fondo: { ...MARCA_BASE.fondo, imagen_url, velo, desenfoque },
  }, listo);
};

const RADIOS: Record<string, [string, string, string]> = {
  redondo: ["16px", "10px", "12px"], recto: ["3px", "2px", "3px"], suave: ["10px", "7px", "9px"], pildora: ["26px", "16px", "999px"],
};
const ESPACIOS: Record<string, string> = { apretado: "0.7", normal: "1", amplio: "1.4" };
const VELOCIDADES: Record<string, string> = { lenta: "1.6", normal: "1", rapida: "0.6" };

/** La marca como variables CSS. Todo color que lleva texto se acerca a la tinta hasta que se lee. */
export function variablesDe(m: Marca): Record<string, string> {
  const { fondo, superficie, tinta, acento, sobre_acento, titulos, secundario } = m.colores;
  const oscuro = luminancia(superficie) < 0.2;
  const tinte = (parte: number) => mezclar(acento, superficie, parte);
  const hundido = mezclar(tinta, fondo, oscuro ? 0.1 : 0.05);
  const papeles = [fondo, superficie, hundido];
  const enlace = leer(acento, [...papeles, tinte(0.12)], tinta);
  // El dinero confirmado siempre es verde; solo cambia de claridad para leerse sobre el fondo del negocio
  const exitoFondo = oscuro ? "#14301F" : "#ECF6EF";
  const exito = leer(oscuro ? "#7FD3A1" : "#276749", [fondo, superficie, exitoFondo], oscuro ? "#FFFFFF" : "#000000");
  const rojoFondo = oscuro ? "#3A1714" : "#FDF1EF";
  const [radio, radioChico, radioBoton] = RADIOS[m.radio] ?? RADIOS.redondo;
  const sombra = (y: number, borron: number, fuerza: number) =>
    `0 ${y}px ${borron}px -${Math.round(borron / 4)}px color-mix(in oklab, ${oscuro ? "#000" : tinta} ${oscuro ? fuerza * 2 : fuerza}%, transparent)`;
  const [s1, s2, s3] = m.estilo.sombra === "ninguna" ? ["none", "none", "none"]
    : m.estilo.sombra === "marcada" ? [sombra(8, 18, 24), sombra(14, 30, 34), sombra(20, 48, 40)]
      : [sombra(1, 3, 10), sombra(6, 16, 12), sombra(16, 40, 24)];
  return {
    "--acento": acento, "--sobre-acento": sobre_acento, "--secundario": secundario ?? acento,
    // Hacia dónde se mueve el acento en un degradado para que el texto del botón se lea mejor, no peor
    "--contra": luminancia(sobre_acento) > luminancia(acento) ? "#000" : "#FFF",
    "--verde": enlace,
    "--verde-oscuro": leer(mezclar(enlace, tinta, 0.8), [...papeles, tinte(0.12)], tinta),
    "--verde-claro": tinte(0.16), "--tinte": tinte(0.05), "--tinte-medio": tinte(0.12), "--tinte-fuerte": tinte(0.26), "--tinte-borde": tinte(0.28),
    "--arena-1": mezclar(tinta, superficie, oscuro ? 0.14 : 0.08), "--arena-2": mezclar(tinta, superficie, 0.18),
    "--nogal": leer(titulos ?? tinta, papeles, tinta), "--tinta": tinta,
    "--gris": leer(mezclar(tinta, fondo, 0.74), papeles, tinta), "--gris-claro": leer(mezclar(tinta, fondo, 0.66), papeles, tinta),
    "--borde": mezclar(tinta, superficie, oscuro ? 0.18 : 0.12), "--borde-fuerte": mezclar(tinta, superficie, oscuro ? 0.32 : 0.24),
    "--fondo": fondo, "--fondo-hundido": hundido, "--blanco": superficie,
    "--rojo": leer(oscuro ? "#FF9C8F" : "#B42318", [fondo, superficie, rojoFondo], tinta), "--rojo-fondo": rojoFondo,
    "--ambar": oscuro ? "#F2C679" : "#8A4A0F", "--ambar-fondo": oscuro ? "#33270F" : "#FDF6E7",
    "--exito": exito, "--sobre-exito": legibleSobre(exito), "--exito-fondo": exitoFondo, "--exito-borde": oscuro ? "#2C5A3E" : "#C4E3CF",
    "--radio": radio, "--radio-chico": radioChico, "--radio-boton": radioBoton,
    "--sombra-1": s1, "--sombra-2": s2, "--sombra-3": s3,
    "--fuente": familia(m.letra.texto), "--fuente-titulo": familia(m.letra.titulos),
    "--escala-titulos": String(m.letra.tamano_titulos / 100), "--espacio-titulos": `${m.letra.espacio_titulos / 100}em`,
    "--espacio": ESPACIOS[m.estilo.espacio] ?? "1", "--vel": VELOCIDADES[m.animaciones.velocidad] ?? "1",
    "--patron": `var(--${m.fondo.patron_color})`, "--patron-fuerza": String(m.fondo.patron_fuerza / 100), "--patron-tamano": String(m.fondo.patron_tamano / 100),
    "font-size": `${(16 * m.letra.tamano_texto) / 100}px`,
    "color-scheme": oscuro ? "dark" : "light",
  };
}

export const clasesDe = (m: Marca) => [
  "marca-raiz", m.letra.mayusculas ? "titulos-mayus" : "",
  ...Object.entries(m.estilo).map(([k, v]) => `e-${k}-${v}`),
  `a-entrada-${m.animaciones.entrada}`, `a-boton-${m.animaciones.boton}`,
].filter(Boolean);

/** Viste toda la página. Regresa cómo quitarlo. */
export function aplicarMarca(m: Marca) {
  const raiz = document.documentElement;
  const variables = variablesDe(m), clases = clasesDe(m);
  bajarLetras(m.letra.titulos, m.letra.texto);
  for (const [k, v] of Object.entries(variables)) raiz.style.setProperty(k, v);
  raiz.classList.add(...clases);
  return () => {
    for (const k of Object.keys(variables)) raiz.style.removeProperty(k);
    raiz.classList.remove(...clases);
  };
}

/** Lo que no se lee con los colores que eligió el negocio. */
export const noSeLee = ({ tinta, fondo, superficie, acento, sobre_acento }: Colores) => [
  ...(seLee(tinta, fondo, superficie) ? [] : ["El texto no se lee bien sobre el fondo o los recuadros."]),
  ...(seLee(sobre_acento, acento) ? [] : ["El texto del botón no se lee bien sobre tu color."]),
];

const guardada = (token: string) => `trama.marca.${token}`;
/** La última marca que se vio en este enlace, para vestir también la espera. */
export function recordarMarca(token: string): Marca | null {
  try {
    const texto = localStorage.getItem(guardada(token));
    return texto ? juntar(MARCA_BASE, JSON.parse(texto)) : null;
  } catch {
    return null; // sin almacenamiento, o algo que ya no se entiende
  }
}
export function guardarMarca(token: string, m: Marca | null) {
  try {
    if (m) localStorage.setItem(guardada(token), JSON.stringify(m));
    else localStorage.removeItem(guardada(token));
  } catch {
    /* sin almacenamiento */
  }
}
