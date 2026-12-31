# Manual para negocios

Guía corta para empezar a cobrar tus pedidos por etapas con Trama. No necesitas saber programar.

## 1. Qué necesitas

- Una cuenta en [pey](https://portal.pey.mx) con una cuenta de pago **CoDi** activa. La CLABE puede
  tardar unos días en activarse con Banxico.
- Una **API key** de pey ligada a esa cuenta CoDi (en el portal, sección Desarrollador).
- Un correo y una contraseña para tu panel.

El dinero siempre llega directo a tu cuenta de pey. Trama no recibe ni retiene tus pagos.

## 2. Registrar tu negocio

1. Entra a `/#/negocio` y elige **Registrar mi negocio**.
2. Llena el nombre del negocio, qué vendes, tu correo, una contraseña (mínimo 8 caracteres) y tu
   API key de pey. La llave se guarda cifrada y nadie la puede ver después.
3. Pica **Crear mi cuenta**.

## 3. Conectar tu webhook (una sola vez)

El webhook es el aviso que manda pey cuando tu cliente paga. Sin él, los pagos no se marcan solos.

1. En tu panel abre la pestaña **Cuenta** y copia la URL de "Conecta tu webhook".
2. En portal.pey.mx abre el engrane de tu API key y elige **Crear Webhook**. Pega la URL.
3. pey te muestra un secreto que empieza con `whsec_`. Cópialo, pégalo en Trama y pica **Guardar**.

En **Tu negocio** debe decir "Llave de pey: Guardada" y "Webhook: Conectado".

## 4. Crear un pedido

1. Pestaña **+ Nuevo pedido**.
2. Escribe el nombre del cliente, el total en pesos y una descripción (por ejemplo "Mesa de nogal
   1.80 m").
3. Elige cómo dividir el cobro:
   - **30 / 40 / 30**: anticipo, avance y liquidación.
   - **50 / 50**: anticipo y liquidación.
   - **Pago único**: todo en un solo pago.
4. Puedes cambiar el nombre de cada etapa, su porcentaje y el texto que verá el cliente al pagar
   (por ejemplo "En producción"). Los porcentajes deben sumar 100 %. Usa **+ Agregar etapa** o
   **quitar** para ajustar.
5. Guarda. La primera etapa queda lista para cobrar.

Si una etapa pasa de $8,000, Trama la cobra en varias partes, porque algunos bancos tienen ese tope
para CoDi. Lo verás marcado como "en partes".

## 5. Mandarle el pedido a tu cliente

En el pedido tienes tres botones:

- **Copiar enlace**: para pegarlo donde quieras.
- **Mandar por WhatsApp**: abre WhatsApp con el mensaje listo.
- **Ver como cliente**: para revisar lo que verá.

Tu cliente abre el enlace y paga desde la app de su banco, de dos formas:

- **Escanear QR**: escanea el código con la opción CoDi o "Pagar con QR" de su banco.
- **Cobro a mi celular**: escribe su celular registrado en CoDi y le llega la solicitud de pago.

Cuando pey confirma el pago, la etapa se marca como **pagada** sola y el pedido avanza.

## 6. Cobrar la siguiente etapa

Las siguientes etapas no se cobran solas: tú decides cuándo.

1. Abre el pedido. Cuando ya no haya ninguna etapa por cobrar, verás el botón
   **Solicitar pago de "Avance"** (o como se llame tu etapa).
2. Si quieres, escribe una nota para el cliente, por ejemplo "Ya terminamos el armado; falta el
   acabado".
3. Pica el botón y vuelve a mandarle el enlace a tu cliente. Es el mismo enlace de siempre.

En **Historial** puedes publicar avances para tu cliente en cualquier momento.

## 7. Factura y complementos de pago

Si facturas el pedido como PPD (pago en parcialidades), sube el XML en **Factura y complementos de
pago**. Trama calcula los datos de cada complemento de pago: parcialidad, saldo anterior, importe
pagado y saldo insoluto.

Trama no timbra CFDI. Usa esos datos en tu sistema de facturación y confirma la forma de pago con tu
contador.

## 8. Ver lo que cobraste

- **Resumen**: lo vendido, lo cobrado, lo que falta por cobrar y cuánto tardan tus clientes en pagar.
  Con **Descargar Excel** bajas todo.
- **Pedidos**: la lista con el estado de cada uno. Con **Exportar a Excel** la bajas.
- **Pagos**: cada pago recibido con su fecha, monto y clave de rastreo.

## 9. Cuando un pago no cuadra

Si un cliente paga de más, paga una etapa que ya estaba pagada o usa un QR viejo, el pago no se aplica
al pedido. Aparece en **Pagos** como pendiente de devolver.

pey no hace devoluciones automáticas, así que la devolución la haces tú por SPEI desde tu banco:

1. En **Pagos**, pica **ver CLABE** para ver la cuenta de quien pagó.
2. Haz la transferencia desde tu banco.
3. Pica **marcar devuelto**.

La CLABE se guarda cifrada y se borra al marcarla como devuelta o a los 30 días.

## 10. Ponerle tu estilo

1. Entra a **Diseño** y elige un estilo listo. A un lado ves cómo queda tu página.
2. En **Logo y foto** sube tu logo. Con **Usar los colores de mi logo** la página toma tus colores.
3. Cambia lo que quieras en las demás secciones y pica **Guardar diseño**. Tus clientes lo ven en ese momento.

El nombre de tu negocio siempre se muestra. El código QR y el verde de lo pagado no cambian, para que tu cliente los
reconozca. Con **Volver al diseño de Trama** quitas todo.

## 11. Preguntas frecuentes

**¿Cuánto tarda en confirmarse un pago?**
Normalmente segundos. En nuestra prueba con dinero real tardó 26 segundos.

**El QR venció y el cliente no pagó.**
Tu cliente solo tiene que volver a abrir el enlace y generar otro.

**¿Puedo cancelar un pedido?**
Sí, con **Cancelar pedido**, siempre que todavía no tenga ningún pago.

**¿Trama cobra algo?**
Trama no agrega comisión. Las comisiones de CoDi y de pey dependen de tu contrato con pey.

**¿Mi cliente necesita instalar algo?**
No. Solo necesita la app de su banco con CoDi.
