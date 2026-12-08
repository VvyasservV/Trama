// Texto base para el hackatón. Revísalo con alguien que sepa de protección de datos antes de operar en serio.
export default function Privacidad() {
  return (
    <article className="tarjeta legal">
      <h1>Aviso de privacidad y condiciones</h1>
      <p className="letra-chica">Última actualización: diciembre de 2026</p>

      <h2>Quién es responsable</h2>
      <p>
        Trama es un sistema de gestión de pedidos desarrollado por Yasser Cruz Miranda para el Hackatón México 2026.
        Cada negocio que usa Trama cobra con su propia cuenta de pey y es responsable de los datos de sus clientes.
        Para dudas escribe al correo de contacto publicado en la entrega del proyecto.
      </p>

      <h2>Qué datos tratamos y para qué</h2>
      <ul>
        <li><strong>Datos del pedido:</strong> nombre del cliente, descripción, montos y avances. Sirven para mostrarte tu pedido y cobrar cada etapa.</li>
        <li>
          <strong>Datos del pago:</strong> monto, fecha, clave de rastreo y la CLABE desde la que pagaste, que envía pey
          al confirmar el cobro. La CLABE solo sirve para devolverte dinero si hace falta.
        </li>
        <li><strong>Celular:</strong> si eliges “cobro a mi celular”, se usa solo para mandar esa solicitud CoDi a través de pey. No se guarda.</li>
        <li><strong>Factura:</strong> si el negocio sube el XML del pedido, guardamos UUID, RFC, total y método de pago para calcular los complementos de pago.</li>
      </ul>

      <h2>Cuánto tiempo los guardamos</h2>
      <ul>
        <li>La CLABE se guarda cifrada y se borra al completar una devolución o a los 30 días.</li>
        <li>Los pedidos y registros de cobro se conservan mientras el negocio los necesite para aclaraciones y obligaciones fiscales.</li>
        <li>La página pública de un pedido solo muestra tu primer nombre; quien tenga el enlace puede verla.</li>
      </ul>

      <h2>Con quién compartimos datos</h2>
      <p>Con pey, que procesa el cobro CoDi, y con el proveedor donde corre el servidor. Nadie más.</p>

      <h2>Tus derechos</h2>
      <p>Puedes pedir acceso, rectificación, cancelación u oposición (derechos ARCO) al negocio o al correo de contacto.</p>

      <h2>Condiciones</h2>
      <ul>
        <li>El dinero va directo de tu cuenta a la del negocio; Trama no recibe ni retiene pagos.</li>
        <li>Si pagaste dos veces o algo salió mal, el negocio te devuelve el dinero por transferencia a la cuenta desde la que pagaste.</li>
        <li>Los datos para complementos de pago son una ayuda; no sustituyen la revisión de un contador ni el timbrado del CFDI.</li>
      </ul>
      <p><a href="#/">← Volver</a></p>
    </article>
  );
}
