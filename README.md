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

Cualquier negocio se registra en `/#/negocio` con su propia API key de pey y su propio secreto de
webhook (se guardan cifrados). Cada negocio ve solo sus pedidos y cobra con su llave; Trama no
recibe ni retiene el dinero. pey confirmó por escrito que este esquema cumple sus reglas.

## Cómo funciona

1. El negocio se registra en `/#/negocio` con su propia API key de pey (se guarda cifrada) y conecta
   su webhook en `/api/webhooks/pey/{negocio_id}`. Luego crea el pedido y lo divide en etapas (30/40/30, 50/50 o las que quiera).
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

```
Cliente (React) ──> FastAPI ──> API de pey ──> CoDi / banco
                       ^                          │
                       └──── webhook firmado ─────┘
Negocio (React) ──> FastAPI ── pedidos, etapas, CFDI, Excel
```

## Estructura

```
backend/
  app/pagos.py          pedidos, etapas, cobros, webhooks, idempotencia y expiración
  app/rep.py            datos de complementos de pago a partir de la factura PPD
  app/excel.py          exportación (pedidos, pagos CoDi, datos para REP)
  app/cfdi/parser.py    lectura segura de CFDI 3.3 y 4.0
  app/pey.py            cliente de la API de pey + simulador local
  app/main.py           rutas de la API
  tests/                pruebas (pytest)
  migraciones/          cambios al esquema de la base (Alembic)
frontend/src/
  Inicio.tsx            portada y demo para el jurado
  Cliente.tsx           página del pedido que ve el cliente
  Negocio.tsx           panel del negocio
ENTREGA.md              textos listos para el Portal del hackatón
```

## Correr en local (modo simulado, sin dinero real)

```bash
# backend
cd backend
pip install -r requirements.txt
PEY_MODE=mock NEGOCIO_TOKEN=demo CODIGO_JURADO=prueba uvicorn --factory app.main:create_app --reload

# frontend (otra terminal)
cd frontend
npm install
npm run dev        # abre http://localhost:5173
```

En modo simulado aparece un aviso amarillo y un botón "Simular pago" que firma un webhook igual al
de pey. Panel del negocio en `/#/negocio` (contraseña `demo`); demo del jurado con el código `prueba`.

Pruebas:

```bash
cd backend
pip install -r requirements-dev.txt
python -m pytest -q
```

Usan SQLite. Para correrlas en Postgres, como en producción, define `TEST_DATABASE_URL` con la URL de una base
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
python -m alembic revision --autogenerate --rev-id 0002 -m "Qué cambia"
```

Revisa el archivo que aparece en `migraciones/versions/` antes de usarlo.

`scripts/respaldo.sh` guarda un respaldo cifrado, lo ensaya en una base temporal y lo restaura en una base vacía.
Usa la URL externa de la base:

```bash
export DATABASE_URL=postgresql://... RESPALDO_CLAVE=una-clave-larga
scripts/respaldo.sh crear
scripts/respaldo.sh probar respaldos/trama-FECHA.dump.gpg
```

Para cambiar de proveedor, crea el respaldo, apunta `DATABASE_URL` a la base nueva y usa `restaurar`. Conserva la
misma `FERNET_KEY`: con ella están cifradas las CLABE y las llaves de pey.

## Accesos y límites

- **Sesiones:** duran 12 horas y se cierran en el servidor al salir. Cambiar la contraseña cierra las demás; cambiar
  `NEGOCIO_TOKEN` cierra todas.
- **Llave de pey y contraseña:** cada negocio las cambia en la pestaña Cuenta.
- **Límites:** 10 intentos de contraseña cada 15 minutos por correo, 10 cobros sin pagar por hora en cada etapa y
  10 solicitudes por día a un mismo celular. También hay límites por IP para entrar, registrarse y usar la demo.
- **Bitácora:** la pestaña Cuenta muestra cuándo se consultó una CLABE, se devolvió un pago, se
  canceló un pedido o se cambió una llave.

Para cambiar `FERNET_KEY` sin perder lo cifrado:

1. Haz un respaldo. Pon la llave nueva en `FERNET_KEY` y la anterior en `FERNET_KEYS_ANTERIORES`, y despliega.
2. Con esas mismas variables y la `DATABASE_URL` de producción, ejecuta `python -m app.rotar` desde `backend/`. Debe
   terminar con «0 sin leer».
3. Quita `FERNET_KEYS_ANTERIORES` y despliega. Guarda la llave anterior mientras conserves respaldos hechos con ella.

## Producción (dinero real)

1. En https://portal.pey.mx crea tu perfil y una cuenta de pago `codi` (Finanzas). Tu CLABE tarda
   unos días en activarse con Banxico; mientras, pey ofrece una cuenta de prueba (ver su documentación).
2. En Desarrollador crea una API key ligada a esa cuenta.
3. Despliega (Docker o `render.yaml`) y, en el engrane de la API key, crea el webhook apuntando a
   `https://TU-DOMINIO/api/webhooks/pey`. Copia el secreto que aparece.
4. Variables: ver `.env.example`. En modo `live` son obligatorias `PEY_API_KEY`,
   `PEY_WEBHOOK_SECRET`, `FERNET_KEY` y `NEGOCIO_TOKEN`.
5. Haz un pago real de $1 con la demo y revisa que el webhook llegue.

## Lo que no hace (todavía)

- No timbra CFDI: da los datos para que el negocio emita el complemento de pago con su sistema.
- La forma de pago "03" (transferencia) para CoDi conviene confirmarla con un contador.
- Cada negocio tiene una sola cuenta: usuarios con roles y sucursales quedan para después. (El registro
  de varios negocios, cada uno con su propia llave de pey, ya funciona.)
