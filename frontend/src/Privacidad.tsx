// Texto base para el hackatón. Revísalo con alguien que sepa de protección de datos antes de operar en serio.
export default function Privacidad({ contacto }: { contacto: string }) {
  return (
    <article className="tarjeta legal">
      <h1>Aviso de privacidad y condiciones</h1>
      <p className="letra-chica">Última actualización: diciembre de 2026</p>

      <h2>Quién es responsable</h2>
      <p>
        Trama es un sistema de gestión de pedidos desarrollado por Yasser Cruz Miranda para el Hackatón México 2026.
        Cualquier negocio puede registrarse y cobrar con su propia cuenta de pey.
      </p>
      <ul>
        <li>
          <strong>Si eres cliente de un negocio:</strong> el responsable de tus datos es el negocio que te vendió (su nombre
          aparece en tu pedido). Trama solo los guarda y procesa por encargo de ese negocio para mostrarte el pedido y cobrarlo.
        </li>
        <li>
          <strong>Si registras tu negocio:</strong> Trama es responsable de los datos de tu cuenta, que se describen abajo.
        </li>
      </ul>
      <p>
        Para dudas, o para pedir acceso, corrección o eliminación de tus datos, escribe a{" "}
        {contacto ? <a href={`mailto:${contacto}`}>{contacto}</a> : "el negocio que te vendió"}.
      </p>

      <h2>Qué datos tratamos y para qué</h2>
      <ul>
        <li><strong>Datos del pedido:</strong> nombre del cliente, descripción, montos y avances. Sirven para mostrarte tu pedido y cobrar cada etapa.</li>
        <li>
          <strong>Datos del pago:</strong> monto, fecha, clave de rastreo y la CLABE desde la que pagaste, que envía pey
          al confirmar el cobro. La CLABE solo sirve para devolverte dinero si hace falta.
        </li>
        <li><strong>Celular:</strong> si eliges “cobro a mi celular”, se usa solo para mandar esa solicitud CoDi a través de pey. Guardamos solo los últimos 4 dígitos, para que confirmes a qué número se mandó, y durante un día un código que no revela el número, para limitar cuántas solicitudes recibe.</li>
        <li><strong>Tu conexión:</strong> para frenar abusos contamos los intentos por dirección IP con un código que no revela la dirección y se borra en unas horas.</li>
        <li><strong>Factura:</strong> si el negocio sube el XML del pedido, guardamos UUID, RFC, total y método de pago para calcular los complementos de pago.</li>
      </ul>

      <h2>Datos de los negocios registrados</h2>
      <ul>
        <li><strong>Nombre del negocio, giro, correo y RFC:</strong> para identificar tu cuenta, comprobar que las facturas son tuyas, dejarte entrar y mostrar tu nombre a tus clientes.</li>
        <li><strong>Contraseña:</strong> no la guardamos; solo guardamos una huella cifrada (hash) que no se puede revertir.</li>
        <li>
          <strong>API key de pey y secreto del webhook:</strong> se guardan cifrados y solo se usan para crear tus cobros y
          confirmar tus pagos en pey. Nadie, ni tú, los puede volver a ver desde Trama.
        </li>
        <li>
          Tus pedidos, pagos y métricas solo los ves tú; ningún otro negocio tiene acceso a ellos.
        </li>
      </ul>

      <h2>Cuánto tiempo los guardamos</h2>
      <ul>
        <li>La CLABE se guarda cifrada y se borra un día después de completar una devolución o a los 30 días del pago. Quedan sus últimos 4 dígitos para reconocer el pago.</li>
        <li>Los pedidos y registros de cobro se conservan mientras el negocio los necesite para aclaraciones y obligaciones fiscales.</li>
        <li>La página pública de un pedido solo muestra tu primer nombre; quien tenga el enlace puede verla.</li>
        <li>Los datos de la cuenta de un negocio se conservan mientras la cuenta exista; si pides darla de baja, se borran junto con tu llave de pey.</li>
      </ul>

      <h2>Con quién compartimos datos</h2>
      <p>
        Con pey, que procesa el cobro CoDi con la llave de cada negocio, y con el proveedor donde corre el servidor.
        No vendemos ni compartimos datos con nadie más.
      </p>

      <h2>Tus derechos</h2>
      <p>
        Puedes pedir acceso, rectificación, cancelación u oposición (derechos ARCO) conforme a la Ley Federal de Protección
        de Datos Personales en Posesión de los Particulares. Si eres cliente, pídelo al negocio que te vendió; si eres un
        negocio registrado, al correo de contacto. También puedes pedir ahí que se borre tu cuenta.
      </p>

      <h2>Condiciones</h2>
      <ul>
        <li>El dinero va directo de tu cuenta a la del negocio; Trama no recibe ni retiene pagos.</li>
        <li>Si pagaste dos veces o algo salió mal, el negocio te devuelve el dinero por transferencia a la cuenta desde la que pagaste.</li>
        <li>Los datos para complementos de pago son una ayuda; no sustituyen la revisión de un contador ni el timbrado del CFDI.</li>
      </ul>

      <h2>Condiciones para negocios</h2>
      <ul>
        <li>Usas tu propia cuenta de pey y aceptas sus condiciones; Trama no es parte de esa relación ni de lo que vendes.</li>
        <li>Eres responsable de lo que vendes, de dar a tus clientes tu propio aviso de privacidad y de devolver pagos que no correspondan.</li>
        <li>Cuida tu contraseña. Si crees que alguien entró a tu cuenta, cambia tu contraseña y tu API key de pey en la pestaña Cuenta del panel.</li>
        <li>Trama es un proyecto de hackatón: se ofrece tal cual, sin garantía de disponibilidad, y una cuenta se puede suspender si se usa para fraude o actividades ilícitas.</li>
      </ul>
      <p><a href="#/">← Volver</a></p>
    </article>
  );
}
