# Trama

Cobra tus pedidos por etapas con CoDi. El negocio crea un pedido (por ejemplo una mesa de $12,000
en anticipo, avance y liquidación), le manda un enlace a su cliente y el cliente paga cada etapa
desde la app de su banco. Cada pago confirmado avanza el pedido solo. Si el negocio sube la factura
PPD del pedido, Trama calcula los datos de cada complemento de pago (parcialidad, saldo anterior,
importe pagado y saldo insoluto).

Proyecto para el Hackatón México 2026.

- Video demo (2:30): https://youtu.be/4yJpd7WA1LE
- Demo en vivo: https://trama-it3f.onrender.com
- Manual para negocios: [docs/manual-negocios.md](docs/manual-negocios.md)

Cualquier negocio se registra en `/#/negocio/registro` y, cuando quiere cobrar, conecta su propia API key de pey y su
propio secreto de webhook (se guardan cifrados). Cada negocio ve solo sus pedidos y cobra con su llave; Trama no
recibe ni retiene el dinero. pey confirmó por escrito que este esquema cumple sus reglas.

## Pruébalo en tu equipo

Con Docker, desde la carpeta del repo:

```bash
docker compose up --build --wait
```

1. Entra al panel en http://localhost:8000/#/negocio, sin correo y con la contraseña `demo`, y crea un pedido.
2. Abre su enlace, genera el cobro y pulsa «Simular pago». La etapa queda pagada sola.

Para ver solo la página de pago, «Ver demostración» en la portada la recorre completa sin tocar la base.

No se mueve dinero: pey está simulado. `docker compose down` la apaga y borra sus datos. Con `make` instalado, los
mismos pasos son `make dev` y `make parar`.

## Cómo funciona

1. El negocio se registra en `/#/negocio/registro` y crea su pedido, dividido en etapas (30/40/30, 50/50 o las que
   quiera). Para cobrar conecta su API key de pey (se guarda cifrada) y su webhook en `/api/webhooks/pey/{negocio_id}`.
   La primera etapa queda lista para cobrar.
2. El cliente abre su enlace `/#/p/{token}` y paga con CoDi: el backend crea el cobro con
   `POST /codi/qr` (QR) o `POST /codi/pn` (al celular). El concepto que ve el cliente en su banco
   dice el folio y la etapa.
3. pey manda el webhook `codi.qr.payment_received` / `codi.pn.payment_received`. El backend:
   - verifica la firma (Standard Webhooks) sobre el cuerpo crudo,
   - descarta el evento si ese `webhook-id` ya se procesó,
   - confirma con `GET /transaction/{id}` que está `PAID`, que es de ese cobro, en MXN y por el monto,
   - registra el pago con `transactionId` único (un pago nunca se cuenta dos veces),
   - marca la etapa como pagada y deja un avance en el historial del pedido.
4. El negocio habilita la siguiente etapa cuando toca ("ya está armada, falta el acabado").
5. Si el cobro vence sin webhook, se consulta `GET /transaction/codi/qr/{idc}` antes de darlo por vencido.
6. Una etapa mayor a `LIMITE_COBRO_MXN` (8,000 por defecto, por el tope de CoDi de algunos bancos)
   se cobra en varias partes.
7. Un pago que no aplica (otro QR, otra moneda, incompleto o a una etapa ya pagada) se guarda para
   devolverlo por SPEI: pey no tiene endpoint de devoluciones, pero manda la CLABE de quien pagó,
   que se guarda cifrada y se borra un día después de devolver o a los 30 días.
8. El negocio registra en Pagos cada devolución que hizo desde su banco, completa o en partes, y tiene un día para
   deshacerla. Lo devuelto se descuenta de la etapa. Un pedido con pagos se puede cancelar cuando todo está devuelto.

El dinero siempre va directo a la cuenta del negocio ligada a su API key; Trama no recibe ni
concentra pagos.

### Un pago, paso a paso

```mermaid
sequenceDiagram
  actor C as Cliente
  participant T as Trama (FastAPI)
  participant B as Base de datos
  participant P as pey
  C->>T: Pagar la etapa
  T->>B: guarda el cobro con una referencia propia
  T->>P: POST /codi/qr o /codi/pn
  P-->>T: id del cobro
  T-->>C: QR o solicitud enviada al celular
  C->>P: autoriza en la app de su banco
  P->>T: webhook firmado
  T->>T: verifica la firma
  T->>P: GET /transaction/{id}
  P-->>T: PAID, monto y moneda
  T->>B: pago único por transactionId y etapa actualizada
  loop mientras espera
    C->>T: ¿cambió algo?
  end
  T-->>C: etapa pagada
```

### Estados de una etapa

```mermaid
stateDiagram-v2
  [*] --> pendiente
  pendiente --> por_cobrar: es la primera, o el negocio la habilita
  por_cobrar --> por_cobrar: pago parcial
  por_cobrar --> pagada: lo pagado cubre el monto
  pagada --> por_cobrar: se registra una devolución
  pagada --> [*]
```

### Decisiones

| Decisión | Motivo | Costo |
|---|---|---|
| El webhook avisa y la API de pey confirma | Un aviso firmado no basta para dar un pago por bueno | Una llamada más por pago |
| Cada negocio usa su propia llave de pey | Trama nunca toca el dinero | Más pasos antes del primer cobro. La llave se pide después de registrarse, no antes |
| Los pagos que no aplican se guardan | Ningún peso se pierde de vista | Hay que llevar las devoluciones |
| Las etapas grandes se cobran en partes | Algunos bancos limitan cada operación CoDi | Más estados que cuidar |
| Cada negocio diseña su página eligiendo de listas, sin escribir CSS | Una hoja de estilos ajena podría tapar el monto o cambiar a quién se le paga | Solo se puede lo que está en el catálogo |
| El verde de lo pagado y el QR no se personalizan | El cliente reconoce igual un pago en cualquier negocio, y cualquier banco lee el código | Una marca verde o con QR de color no lo verá ahí |
| Nunca se espera a pey con una transacción abierta | Si pey tarda, los demás siguen pudiendo pagar | Al volver hay que leer todo de nuevo |

## Estructura

```
backend/
  app/pagos.py          pedidos, etapas, cobros, webhooks, idempotencia y expiración
  app/rep.py            datos de complementos de pago a partir de la factura PPD
  app/marca.py          diseño de cada negocio: opciones permitidas e imágenes
  app/excel.py          exportación (pedidos, pagos CoDi, datos para REP)
  app/cfdi/parser.py    lectura segura de CFDI 3.3 y 4.0
  app/pey.py            cliente de la API de pey + simulador local
  app/main.py           rutas de la API
  app/conciliar.py      busca en pey los pagos que no llegaron por webhook
  app/registro.py       registros por petición, sin datos delicados
  app/avisos.py         avisos cuando algo falla
  tests/                pruebas (pytest)
  migraciones/          cambios al esquema de la base (Alembic)
frontend/src/
  Inicio.tsx            portada
  Demostracion.tsx      la página de pago con un servidor de mentira en el navegador (servidorDemo.ts)
  Cliente.tsx           página del pedido que ve el cliente
  Negocio.tsx           panel del negocio
  marca/                diseño de cada negocio: editor, estilos listos, colores y vista previa
ENTREGA.md              textos listos para el Portal del hackatón
```

## Desarrollo sin Docker

```bash
# backend
cd backend
pip install -r requirements-dev.txt
PEY_MODE=mock NEGOCIO_TOKEN=demo uvicorn --factory app.main:create_app --reload

# frontend (otra terminal)
cd frontend
npm install
npm run dev        # abre http://localhost:5173
```

«Simular pago» firma un webhook igual al de pey, así que recorre el mismo código que un pago real.

Pruebas:

```bash
make instalar      # una vez; agrega PYTHON=/ruta/completa/al/python si usas un entorno virtual
make test          # servidor e interfaz
make ci            # además el linter, el build y un recorrido completo en un navegador
```

El recorrido (`npm run e2e`) paga en tamaño de celular y de computadora, solo con el teclado y con la red caída, y revisa
la accesibilidad de cada pantalla con axe.

Las pruebas del servidor usan SQLite. Para correrlas en Postgres, como en producción, define `TEST_DATABASE_URL` con la URL de una base
de pruebas; cada prueba crea y borra su propio esquema.

Las versiones de Python están fijas en `requirements.txt` y `requirements-dev.txt`. Para cambiarlas, edita los
archivos `.in` y ejecuta, desde `backend/`:

```bash
uv pip compile --universal --python-version 3.12 --generate-hashes requirements.in -o requirements.txt
uv pip compile --universal --python-version 3.12 --generate-hashes requirements-dev.in -o requirements-dev.txt
```

## Pagos que no llegan por webhook

Al arrancar y cada 5 minutos, la app pide a pey los pagos de las últimas 72 horas y registra los que falten. También se
puede correr a mano desde `backend/`:

```bash
python -m app.conciliar
```

Los pagos que entraron con la llave del negocio y no son de ningún pedido aparecen en el panel, en Pagos.

Si la app estuvo apagada más de tres días, o la llave de pey dejó de funcionar ese tiempo, busca más atrás al
recuperarla. Se puede repetir sin duplicar pagos:

```bash
python -m app.conciliar --dias 10
```

Si el resultado trae `error`, pey no respondió o mandó datos que no se pudieron leer. Compara esos días con las
transacciones del portal de pey antes de darlos por revisados.

## Facturas

El panel acepta la factura de ingreso del pedido, en pesos y emitida por el RFC del negocio, y no deja usar la misma en
dos pedidos. Cada negocio guarda su RFC en Cuenta; el del negocio principal va en `NEGOCIO_RFC`. Si el total no
coincide, si la factura no es PPD o si es posterior a un pago, se guarda y se avisa.

## Base de datos

El esquema se cambia con Alembic. La app aplica las migraciones pendientes al arrancar, también sobre bases creadas
antes de usarlas. Para agregar una, cambia los modelos de `app/db.py` y ejecuta desde `backend/`:

```bash
python -m alembic revision --autogenerate --rev-id 0006 -m "Qué cambia"
```

Usa el número que sigue y revisa el archivo que aparece en `migraciones/versions/` antes de usarlo.

`scripts/respaldo.sh` guarda un respaldo cifrado, lo ensaya en una base temporal y lo restaura en una base vacía.
Usa la URL externa de la base:

```bash
export DATABASE_URL=postgresql://... RESPALDO_CLAVE=una-clave-larga
scripts/respaldo.sh crear
scripts/respaldo.sh probar respaldos/trama-FECHA.dump.gpg
```

Para cambiar de proveedor, crea el respaldo, apunta `DATABASE_URL` a la base nueva y usa `restaurar`. Conserva la
misma `FERNET_KEY`: con ella están cifradas las CLABE y las llaves de pey.

## Operación

- `GET /api/salud` responde mientras el proceso viva. `GET /api/listo` comprueba también la base y da 503 si no contesta:
  apunta ahí tu monitor externo.
- En producción cada línea del registro es un JSON con `request_id`, que también va en la cabecera `X-Request-ID`, y el
  negocio, cobro o webhook del que se trata. El token del enlace, las CLABE y los secretos salen tapados.
- Con `AVISOS_URL` (un webhook de Slack o Discord) llega un aviso si los pagos de un negocio fallan 15 minutos seguidos
  al conciliarse, o si entra un pago sin pedido. No lleva montos ni nombres. Mientras la app duerme no revisa nada.
- `CONTACTO_PRIVACIDAD` es el correo que sale en el aviso de privacidad.

Consultas a la base por vista, con 50 pedidos pagados en parte. `tests/test_consultas.py` no deja que pasen de 10:

| Vista | Antes | Ahora |
|---|---|---|
| Pedidos | 102 | 4 |
| Pagos | 153 | 3 |
| Resumen | 252 | 6 |
| Excel | 302 | 7 |

## Accesos y límites

- **Sesiones:** duran 12 horas y se cierran en el servidor al salir. Cambiar la contraseña cierra las demás; cambiar
  `NEGOCIO_TOKEN` cierra todas.
- **Llave de pey y contraseña:** cada negocio las cambia en la pestaña Cuenta.
- **Límites:** 10 intentos de contraseña cada 15 minutos por correo, 10 cobros sin pagar por hora en cada etapa y
  10 solicitudes por día a un mismo celular. También hay límites por IP para entrar y registrarse.
- **Bitácora:** la pestaña Cuenta muestra cuándo se consultó una CLABE, se devolvió un pago, se
  canceló un pedido, se cambió una llave o el diseño.

Para cambiar `FERNET_KEY` sin perder lo cifrado:

1. Haz un respaldo. Pon la llave nueva en `FERNET_KEY` y la anterior en `FERNET_KEYS_ANTERIORES`, y despliega.
2. Con esas mismas variables y la `DATABASE_URL` de producción, ejecuta `python -m app.rotar` desde `backend/`. Debe
   terminar con «0 sin leer».
3. Quita `FERNET_KEYS_ANTERIORES` y despliega. Guarda la llave anterior mientras conserves respaldos hechos con ella.

## Diseño de cada negocio

En la pestaña **Diseño** el negocio cambia el aspecto de su página de pago: 14 estilos listos y, después, logo, foto,
colores, letras, recuadros, botones, etapas, fondo, marca de agua, animaciones, pantalla de carga y textos. A un lado ve
su página real con cobros simulados.

- `opciones.json` es el catálogo. Una prueba revisa que coincida con lo que acepta `app/marca.py`. Para agregar una
  opción hay que ponerla en los dos y escribir su regla en `esencia.css`.
- Los colores que no se leen se avisan con un botón para arreglarlos; los tonos secundarios se ajustan solos.
- Las imágenes (PNG, JPG o WebP de hasta 600 KB) se guardan en la base, porque el disco de Render gratis se borra en
  cada despliegue. Las que dejan de usarse se eliminan. No se aceptan SVG, que pueden traer código.
- Con «reducir movimiento» activado en el dispositivo se apagan las animaciones.

## Producción (dinero real)

1. En https://portal.pey.mx crea tu perfil y una cuenta de pago `codi` (Finanzas). Tu CLABE tarda
   unos días en activarse con Banxico; mientras, pey ofrece una cuenta de prueba (ver su documentación).
2. En Desarrollador crea una API key ligada a esa cuenta.
3. Despliega (Docker o `render.yaml`) y, en el engrane de la API key, crea el webhook apuntando a
   `https://TU-DOMINIO/api/webhooks/pey`. Copia el secreto que aparece.
4. Variables: ver `.env.example`. En modo `live` son obligatorias `PEY_API_KEY`,
   `PEY_WEBHOOK_SECRET`, `FERNET_KEY` y `NEGOCIO_TOKEN`.
5. Crea un pedido de $1 en tu panel, págalo desde su enlace y revisa que el webhook llegue.

## Lo que no hace (todavía)

- No timbra CFDI: da los datos para que el negocio emita el complemento de pago con su sistema.
- La forma de pago "03" (transferencia) para CoDi conviene confirmarla con un contador.
- Cada negocio tiene una sola cuenta: usuarios con roles y sucursales quedan para después. (El registro
  de varios negocios, cada uno con su propia llave de pey, ya funciona.)
