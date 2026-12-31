import { useEffect } from "react";

type Letra = [familia: string, respaldo: "serif" | "sans-serif" | "monospace", bajar?: () => Promise<unknown>[]];
/** Las dos primeras ya vienen con la página; las demás se bajan solo si el negocio las eligió. */
const LETRAS: Record<string, Letra> = {
  "Fraunces": ["Fraunces Variable", "serif"],
  "Figtree": ["Figtree Variable", "sans-serif"],
  "Instrument Serif": ["Instrument Serif", "serif", () => [import("@fontsource/instrument-serif/latin-400.css")]],
  "Bricolage Grotesque": ["Bricolage Grotesque", "sans-serif", () => [import("@fontsource/bricolage-grotesque/latin-600.css")]],
  "Playfair Display": ["Playfair Display", "serif", () => [import("@fontsource/playfair-display/latin-600.css")]],
  "Abril Fatface": ["Abril Fatface", "serif", () => [import("@fontsource/abril-fatface/latin-400.css")]],
  "Cinzel": ["Cinzel", "serif", () => [import("@fontsource/cinzel/latin-600.css")]],
  "Bebas Neue": ["Bebas Neue", "sans-serif", () => [import("@fontsource/bebas-neue/latin-400.css")]],
  "Righteous": ["Righteous", "sans-serif", () => [import("@fontsource/righteous/latin-400.css")]],
  "Pacifico": ["Pacifico", "serif", () => [import("@fontsource/pacifico/latin-400.css")]],
  "Caveat": ["Caveat", "serif", () => [import("@fontsource/caveat/latin-700.css")]],
  "Permanent Marker": ["Permanent Marker", "sans-serif", () => [import("@fontsource/permanent-marker/latin-400.css")]],
  "Work Sans": ["Work Sans", "sans-serif", () => [import("@fontsource/work-sans/latin-400.css"), import("@fontsource/work-sans/latin-600.css")]],
  "Nunito": ["Nunito", "sans-serif", () => [import("@fontsource/nunito/latin-400.css"), import("@fontsource/nunito/latin-700.css")]],
  "Lora": ["Lora", "serif", () => [import("@fontsource/lora/latin-400.css"), import("@fontsource/lora/latin-600.css")]],
  "IBM Plex Mono": ["IBM Plex Mono", "monospace", () => [import("@fontsource/ibm-plex-mono/latin-400.css"), import("@fontsource/ibm-plex-mono/latin-600.css")]],
};
export const PARA_LEER = ["Figtree", "Work Sans", "Nunito", "Lora", "IBM Plex Mono"];
export const TODAS = Object.keys(LETRAS);

export const familia = (letra: string) => {
  const [nombre, respaldo] = LETRAS[letra] ?? LETRAS.Figtree;
  return `"${nombre}", ${respaldo}`;
};

const pedidas = new Set<string>();
export function bajarLetras(...letras: string[]) {
  for (const l of letras) {
    if (pedidas.has(l)) continue;
    pedidas.add(l);
    Promise.all(LETRAS[l]?.[2]?.() ?? []).catch(() => pedidas.delete(l)); // sin red se ve con la letra del sistema
  }
}
export const useLetras = (letras: string[]) => useEffect(() => bajarLetras(...letras), [letras]);
