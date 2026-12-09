# Textos para la entrega en pey.build

Copia cada sección en su campo del Portal. Cambia lo que esté entre [corchetes].

## Nombre del proyecto

Trama

## Descripción (máximo 500 palabras)

Talleres, fabricantes y servicios por encargo en México cobran casi todo por etapas: un anticipo
para empezar, un pago a medio trabajo y la liquidación al entregar. Hoy eso se hace persiguiendo
transferencias por WhatsApp, revisando capturas de pantalla y anotando en una libreta quién pagó
qué. Con tarjeta, cada pago deja una comisión y muchos clientes ni siquiera pueden pagar así.

Trama convierte cada pedido en un enlace. El negocio crea el pedido, lo divide en etapas (por
ejemplo 30/40/30) y se lo manda a su cliente. El cliente ve el avance de su pedido y, cuando toca,
paga la etapa desde la app de su banco con CoDi: escanea un QR o recibe la solicitud de cobro en su
celular. En cuanto el banco confirma, el pedido avanza solo ("En producción", "Lista para
entregar", "Liquidado") y queda en el historial. Para un negocio mediano, Trama además liga cada
pago con la factura PPD del pedido y prepara los datos base de cada complemento de pago (parcialidad,
saldo anterior, importe pagado y saldo insoluto), y exporta todo a Excel para su contador.

**Cómo usa la API de pey.** CoDi es el motor del flujo: ningún pedido avanza sin un pago confirmado.

- Cada etapa genera su cobro con `POST /codi/qr` o `POST /codi/pn`, con un concepto que dice el
  folio y la etapa, para que el cliente sepa exactamente qué paga.
- El webhook `codi.qr.payment_received` / `codi.pn.payment_received` se verifica con su firma
  (Standard Webhooks) y se confirma con `GET /transaction/{id}` antes de aplicar el pago: debe estar
  pagado, ser de ese cobro, en pesos y por el monto.
- Cada `transactionId` se registra una sola vez y los webhooks repetidos se descartan, así un pago
  nunca avanza dos veces el pedido.
- Si un cobro vence sin aviso, se consulta `GET /transaction/codi/qr/{idc}` antes de darlo por
  vencido, para no perder pagos reales.
- Las etapas mayores al límite por cobro (configurable; $8,000 por defecto, por el tope de CoDi de
  algunos bancos) se cobran en varias partes, cada una con su propio cobro y su propia conciliación.
- Si un pago no aplica (repetido, incompleto o de otra moneda), queda registrado para revisarlo y
  devolverlo por SPEI. Cuando pey envía la CLABE del pagador, se guarda cifrada para hacer la
  devolución.

Cualquier negocio puede registrarse en Trama con su propia llave de pey y su propio secreto de
webhook. Trama solo orquesta los cobros: no cobra a nombre de terceros, no concentra ni retiene
fondos. El dinero va directo de la cuenta del cliente a la del negocio, al instante, y Trama no
cobra comisión por transacción. pey confirmó por escrito (Ramón Orraca, 8 de diciembre de 2026) que este
esquema "es correcto y cumple con las reglas" mientras cada negocio use su propia API key y el dinero
no pase por nosotros. Un panel muestra lo cobrado y lo pendiente, cuánto tarda un cliente en pagar desde que
le toca y cuánto habría costado cobrar con tarjeta.

Trama no timbra CFDI: entrega los datos base del complemento (los impuestos y demás datos fiscales
los completa el negocio) para que lo emita con su sistema de facturación.

## Demo pública

https://trama-it3f.onrender.com

## Video (máximo 3 minutos)

https://youtu.be/4yJpd7WA1LE (2:30, incluye un cobro real de $1 con CoDi desde BBVA)

## Instrucciones para probar (máximo 1000 palabras)

**Como cliente (recorrido principal, 3 minutos):**

1. Abre https://trama-it3f.onrender.com. Si nadie la ha usado en un rato, la primera carga puede tardar
   hasta un minuto mientras el servidor despierta; después responde al instante.
2. En "Pruébalo como cliente" escribe el código **[CODIGO_JURADO]** y haz clic en "Abrir pedido de
   muestra". Se crea un pedido de demostración: una mesa de nogal de $12,000 en tres etapas
   (anticipo $3,600, avance $4,800 y liquidación $3,600). Para que la prueba no cueste, cada etapa
   se cobra en **$1.00 con CoDi real**; la pantalla lo avisa antes de pagar. Este código es solo
   para el jurado y se desactiva después de la evaluación.
3. En "Anticipo" elige "Escanear QR" (o "Cobro a mi celular" con tu número registrado en CoDi) y
   haz clic en "Pagar $1.00 con CoDi".
4. Abre la app de tu banco, entra a CoDi o "Pagar con QR", escanea y confirma. La página se
   actualiza sola: la etapa queda pagada, el estado cambia a "En producción" y aparece en el
   historial.
5. Haz de taller: clic en "Avisar que 'Avance de producción' ya se puede pagar" y paga esa etapa.
   Repite con la liquidación hasta ver "Pedido liquidado".

**Como negocio (opcional):**

6. Entra a https://trama-it3f.onrender.com/#/negocio con la contraseña **[NEGOCIO_TOKEN]**.
7. En "Pedidos" abre el pedido de demostración: verás las etapas pagadas, la factura PPD de muestra
   y la tabla con los datos de cada complemento de pago. En "Resumen", "Descargar Excel" baja
   pedidos, pagos CoDi y datos para REP.
8. En "+ Nuevo pedido" puedes crear uno con las plantillas 30/40/30, 50/50 o pago único. Si una
   etapa rebasa $8,000, el sistema avisa que se cobrará en partes.
9. "Resumen" muestra lo cobrado, lo pendiente, tiempos de pago y la comisión que se habría pagado
   con tarjeta.

Notas:
- Cada cobro vence a los 10 minutos; después se puede generar otro.
- Si pagas dos veces el mismo QR, el segundo pago aparece en "Pagos" como "devolver"; escríbenos a
  [tu correo] con la clave de rastreo y te lo regresamos por SPEI.
- Pruebas automáticas: `cd backend && python -m pytest`. Cubren el flujo por etapas, cobros en
  partes, firma y duplicados de webhooks, pagos que no aplican, cobros vencidos, la demo y los
  datos de complementos de pago.

## Componentes previos y de terceros

Todo el código se escribió durante el periodo del hackatón. Una parte (cliente de la API de pey,
verificación de webhooks, registro idempotente de pagos y lector de CFDI) se escribió primero para
otro proyecto propio del mismo periodo, Cuadra (revisión de lotes de CFDI), y se reutilizó aquí.
Trama es un producto distinto: pedidos por etapas, página del cliente, cobros en partes y datos de
complementos de pago.

Librerías y servicios de terceros, usados bajo sus licencias:

- Backend: FastAPI, Uvicorn, SQLAlchemy, psycopg, openpyxl, defusedxml, httpx, cryptography,
  pydantic-settings, python-multipart, standardwebhooks, pytest.
- Frontend: React, Vite, TypeScript, qrcode.react.
- Servicios: API de pey (CoDi), [Render / proveedor de hosting].
- La factura del pedido de demostración es sintética (RFC genérico de público en general).

## Integrantes

- Yasser Vladimir Cruz Miranda
