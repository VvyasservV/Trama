/** Botones de opción nativos: las flechas del teclado y el lector de pantalla funcionan sin código extra. */
export default function Opciones<T extends string>({ nombre, etiqueta, valor, opciones, cambiar }: {
  nombre: string; etiqueta: string; valor: T; opciones: [T, string][]; cambiar: (v: T) => void;
}) {
  return (
    <div className="selector" role="radiogroup" aria-label={etiqueta}>
      {opciones.map(([v, texto]) => (
        <label key={v} className={v === valor ? "activo" : ""}>
          <input type="radio" name={nombre} checked={v === valor} onChange={() => cambiar(v)} />
          {texto}
        </label>
      ))}
    </div>
  );
}
