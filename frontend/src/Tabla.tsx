import type { Key, ReactNode } from "react";

export interface Fila {
  clave: Key;
  celdas: ReactNode[];
  /** Atajo para el ratón: la fila entera abre lo mismo que su enlace. */
  abrir?: () => void;
}

/** En pantallas angostas cada fila se ve como una tarjeta, con el nombre de la columna junto al dato. */
export default function Tabla({ columnas, filas, clase = "" }: { columnas: string[]; filas: Fila[]; clase?: string }) {
  return (
    <table className={`tabla ${clase}`}>
      <thead><tr>{columnas.map((c, i) => c ? <th key={i} scope="col">{c}</th> : <td key={i} />)}</tr></thead>
      <tbody>
        {filas.map((f) => (
          <tr key={f.clave} onClick={f.abrir && ((e) => { if (!(e.target as Element).closest("a, button")) f.abrir!(); })}>
            {f.celdas.map((c, i) => <td key={i} data-etiqueta={columnas[i] || undefined}><div>{c}</div></td>)}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
