const canales = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
export const aHex = (c: number[]) => `#${c.map((v) => Math.round(v).toString(16).padStart(2, "0")).join("")}`.toUpperCase();
/** `parte` de `a` sobre `b`, de 0 a 1. */
export const mezclar = (a: string, b: string, parte: number) =>
  aHex(canales(a).map((v, i) => v * parte + canales(b)[i] * (1 - parte)));

export function luminancia(hex: string) {
  const [r, g, b] = canales(hex).map((v) => (v / 255 <= 0.04045 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function contraste(a: string, b: string) {
  const [clara, oscura] = [luminancia(a), luminancia(b)].sort((x, y) => y - x);
  return (clara + 0.05) / (oscura + 0.05);
}

const peor = (color: string, fondos: string[]) => Math.min(...fondos.map((f) => contraste(color, f)));
export const seLee = (color: string, ...fondos: string[]) => peor(color, fondos) >= 4.5;

/** Blanco o negro, el que mejor se lea sobre todos esos fondos. Sobre uno solo siempre alcanza 4.5. */
export const legibleSobre = (...fondos: string[]) => (peor("#FFFFFF", fondos) >= peor("#000000", fondos) ? "#FFFFFF" : "#000000");

/** El mismo color, acercado a `hacia` solo lo necesario para que se lea. */
export function leer(color: string, fondos: string[], hacia: string) {
  for (let parte = 1; parte > 0; parte -= 0.05) {
    const c = mezclar(color, hacia, parte);
    if (seLee(c, ...fondos)) return c;
  }
  return hacia;
}
