import { aHex, legibleSobre, mezclar, seLee } from "./color";
import type { Colores } from "./tema";

/** Cambia solo lo que no se lee: el texto y, si fondo y recuadros piden textos opuestos, los recuadros. */
export function legible(c: Colores): Colores {
  const r = { ...c };
  if (!seLee(r.tinta, r.fondo, r.superficie)) r.tinta = legibleSobre(r.fondo, r.superficie);
  if (!seLee(r.tinta, r.fondo, r.superficie)) {
    r.tinta = legibleSobre(r.fondo);
    r.superficie = r.fondo;
  }
  if (!seLee(r.sobre_acento, r.acento)) r.sobre_acento = legibleSobre(r.acento);
  return r;
}

/** Paleta completa a partir del color de la marca, en versión clara u oscura. */
export function paletaDe(acento: string, secundario?: string, oscura = false): Colores {
  const [fondo, superficie, tinta] = oscura
    ? [mezclar(acento, "#0E0E10", 0.06), mezclar(acento, "#1B1B1E", 0.08), "#F7F4EF"]
    : [mezclar(acento, "#FBF8F3", 0.05), "#FFFFFF", mezclar(acento, "#161412", 0.12)];
  return { fondo, superficie, tinta, acento, sobre_acento: legibleSobre(acento), secundario: secundario ?? null, titulos: null };
}

/** Los dos colores vivos con más presencia en una imagen (píxeles RGBA). Ignora transparente, blanco, negro y grises. */
export function masUsados(datos: Uint8ClampedArray): string[] {
  const cajas = new Map<number, number[]>();
  for (let i = 0; i < datos.length; i += 4) {
    const [r, g, b, a] = datos.subarray(i, i + 4);
    if (a < 128 || Math.max(r, g, b) - Math.min(r, g, b) < 40) continue;
    const llave = ((r >> 5) << 6) | ((g >> 5) << 3) | (b >> 5);
    const c = cajas.get(llave) ?? [0, 0, 0, 0];
    [r, g, b, 1].forEach((v, k) => { c[k] += v; });
    cajas.set(llave, c);
  }
  const orden = [...cajas.values()].sort((x, y) => y[3] - x[3]).map((c) => c.slice(0, 3).map((v) => v / c[3]));
  const lejos = (x: number[], y: number[]) => Math.hypot(...x.map((v, i) => v - y[i])) > 90;
  const otro = orden.find((c) => lejos(c, orden[0]));
  return [orden[0], otro].flatMap((c) => (c ? [aHex(c)] : []));
}

export async function coloresDeImagen(url: string): Promise<string[]> {
  const img = new Image();
  img.src = url;
  await img.decode();
  const lienzo = document.createElement("canvas");
  lienzo.width = lienzo.height = 96;
  const ctx = lienzo.getContext("2d")!;
  ctx.drawImage(img, 0, 0, 96, 96);
  return masUsados(ctx.getImageData(0, 0, 96, 96).data);
}

/** Reduce la foto en el navegador: una de 6 MB del celular queda en unos 150 kB. */
export async function comprimir(archivo: File, maxLado: number): Promise<Blob> {
  const bitmap = await createImageBitmap(archivo).catch(() => { throw new Error("No pude leer esa imagen. Prueba con un PNG o JPG."); });
  try {
    const escala = Math.min(1, maxLado / Math.max(bitmap.width, bitmap.height));
    const lienzo = document.createElement("canvas");
    lienzo.width = Math.max(1, Math.round(bitmap.width * escala));
    lienzo.height = Math.max(1, Math.round(bitmap.height * escala));
    lienzo.getContext("2d")!.drawImage(bitmap, 0, 0, lienzo.width, lienzo.height);
    for (const [tipo, calidad] of [["image/webp", 0.82], ["image/png", 1], ["image/jpeg", 0.75]] as const) {
      const blob = await new Promise<Blob | null>((ok) => lienzo.toBlob(ok, tipo, calidad));
      if (blob?.type === tipo && blob.size <= 550_000) return blob;
    }
    throw new Error("La imagen pesa mucho. Prueba con una más chica.");
  } finally {
    bitmap.close();
  }
}
