=== Trama: Paga con CoDi ===
Contributors: vvyasservv
Tags: codi, pagos, mexico, woocommerce, spei
Requires at least: 6.0
Tested up to: 6.9
Requires PHP: 7.4
WC requires at least: 8.0
Stable tag: 0.1.0
License: GPLv2 or later

Cobra con CoDi, sin comisión, desde la app del banco de tu cliente. Y si vendes cosas a la medida, cobra por etapas: anticipo, avance y liquidación.

== Description ==

* Pago con QR CoDi en la compu o cobro directo al celular del cliente.
* El pedido se marca pagado solo cuando pey confirma la transacción (el webhook es solo la señal).
* **Cobro por etapas**: marca un producto como "Cobrar por etapas" con un plan como `Anticipo:30, Avance:40, Liquidación:30`.
  El cliente paga el anticipo al comprar; tú habilitas la siguiente etapa desde el pedido y le llega un correo con su enlace para pagar.
* Pagos que no cuadran (monto menor, otra moneda, etapa ya pagada) quedan anotados para devolverlos y no se aplican.
* Compatible con HPOS y con el checkout de bloques.
* Tu API key de pey no se guarda en WordPress: va cifrada (KMS) al backend de Trama en AWS.

== Installation ==

1. Despliega el backend (carpeta `backend/`, `cdk deploy`) y copia la salida `UrlApi`.
2. Sube este plugin y actívalo. La moneda de la tienda debe ser MXN.
3. WooCommerce > Ajustes > Pagos > Trama: pega la URL, tu API key de pey y guarda.
4. En portal.pey.mx crea un webhook con la URL que aparece en los ajustes y pega su secreto `whsec_...`. Guarda otra vez.

== Changelog ==

= 0.1.0 =
* Primera versión: pago con CoDi (QR y push) y cobro por etapas.
