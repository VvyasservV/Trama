# Trama para WooCommerce

Plugin de WordPress para cobrar pedidos de WooCommerce con **CoDi** (sin comisión) usando la API de
[pey](https://docs.pey.mx), con **cobro por etapas**: anticipo, avance y liquidación.

Es un componente separado de Trama: no comparte código en tiempo de ejecución con la app principal
(FastAPI en Render). Copia y adapta su lógica de pey (cliente, firma de webhooks, confirmación con
`GET /transaction`, idempotencia) a un backend serverless en AWS.

## Arquitectura

```
WooCommerce (plugin PHP)  ──HTTPS + token──▶  API Gateway (HTTP API)
        ▲                                         │
        │ aviso firmado (HMAC)                    ▼
        └──────────────────────────────  Lambda Python 3.12  ──▶  API de pey (CoDi QR / push)
                                              │      ▲
                                              ▼      │ webhook firmado (Standard Webhooks)
                                          DynamoDB   └──────────── pey
                                          KMS (llaves de pey cifradas)
                                          EventBridge cada 5 min (barrido de pagos sin webhook)
```

- **AWS CDK** (`backend/infra/stack.py`): una tabla DynamoDB, tres Lambdas (API, webhook, barrido),
  HTTP API con límite de peticiones, llave KMS con rotación y una regla de EventBridge.
- **Lambdas** (`backend/lambdas/trama_wc/`): solo librería estándar + boto3, sin nada que empaquetar.
- **Plugin** (`plugin/trama-codi-woocommerce/`): PHP 7.4+, sin paso de compilación. HPOS y checkout de bloques.

### Reglas de dinero (las mismas de Trama)

- El webhook solo avisa; el pago se confirma con `GET /transaction/{id}` antes de aplicar nada.
- Cada `transactionId` se aplica una sola vez (escritura condicional en DynamoDB) y cada webhook se procesa una vez.
- Un pago que no cuadra (monto menor, otra moneda, etapa ya pagada) se anota para devolver y no se aplica.
- Un aviso firmado por una tienda nunca toca cobros de otra.
- WordPress tampoco confía en los avisos: siempre vuelve a consultar al backend.
- La API key de pey se cifra con KMS (contexto = id de tienda) y nunca se guarda en WordPress.

### Cobro por etapas

1. En el producto marcas "Cobrar por etapas" y un plan (`Anticipo:30, Avance:40, Liquidación:30`).
2. Al comprar, el cliente paga el anticipo con CoDi. Si el carrito trae otras cosas (productos normales, envío), se cobran completas en el anticipo; solo se reparte lo que va por etapas. El pedido queda en **Pago por etapas**.
3. Cuando avanzas, en el pedido das clic en **Cobrar Avance**: al cliente le llega un correo con su enlace.
4. Al pagar la última etapa el pedido pasa a *Procesando* (`payment_complete`).

## API del backend

| Método | Ruta | Para qué |
|---|---|---|
| POST | `/v1/tiendas` | Registra la tienda (API key de pey, secreto de webhook). Regresa token. |
| GET/PATCH | `/v1/tienda` | Ver / cambiar llaves |
| POST | `/v1/pedidos` | Crea un pedido con sus etapas (idempotente por `ref`) |
| GET | `/v1/pedidos/{ref}` | Estado del pedido y QR vigente |
| POST | `/v1/pedidos/{ref}/cobros` | Cobra la etapa actual (`qr` o `push`) |
| POST | `/v1/pedidos/{ref}/etapas/{n}/habilitar` | La tienda habilita la siguiente etapa |
| POST | `/v1/webhooks/{tienda}` | Webhook de pey (firma verificada con el secreto de esa tienda) |

## Desplegar

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
npm i -g aws-cdk
cdk bootstrap        # una vez por cuenta/región
cdk deploy -c codigo_registro=UN_CODIGO_TUYO   # imprime UrlApi
```

Con `codigo_registro`, solo quien tenga ese código puede dar de alta tiendas (se pega una vez en los
ajustes del plugin). Sin él, el alta queda abierta y solo la frena el límite de 1 petición/s de esa ruta.

Luego sube `trama-codi-woocommerce.zip` (`./scripts/empaquetar.sh`) a tu WordPress y sigue el
`readme.txt` del plugin.

## Probar

```bash
cd backend
pip install -r requirements-dev.txt
python -m pytest -q                    # reglas, firma, Lambdas y plantilla de CDK
python dev/servidor_local.py &         # backend local con DynamoDB y pey simulados
php ../plugin/tests/run.php            # plugin contra el backend local
```
