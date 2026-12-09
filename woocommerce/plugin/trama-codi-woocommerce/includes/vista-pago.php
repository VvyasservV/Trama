<?php
/**
 * Vista de pago con CoDi. Variables: $order.
 */
defined( 'ABSPATH' ) || exit;
?>
<section id="trama-pago" class="trama-pago" aria-live="polite">
	<h2 class="trama-titulo"><?php esc_html_e( 'Paga con CoDi', 'trama-codi' ); ?></h2>
	<p class="trama-etapa" data-trama="etapa"></p>
	<div class="trama-qr" data-trama="qr"><span class="trama-cargando"></span></div>
	<p class="trama-estado" data-trama="estado"><?php esc_html_e( 'Preparando tu cobro…', 'trama-codi' ); ?></p>
	<ol class="trama-pasos">
		<li><?php esc_html_e( 'Abre la app de tu banco y busca CoDi o "Cobrar/Pagar con QR".', 'trama-codi' ); ?></li>
		<li><?php esc_html_e( 'Escanea el código y confirma el pago.', 'trama-codi' ); ?></li>
		<li><?php esc_html_e( 'Esta página se actualiza sola en cuanto llega tu pago.', 'trama-codi' ); ?></li>
	</ol>
	<details class="trama-push">
		<summary><?php esc_html_e( '¿Estás en el celular? Recibe el cobro en tu app', 'trama-codi' ); ?></summary>
		<form data-trama="push">
			<label for="trama-tel"><?php esc_html_e( 'Celular ligado a tu banco (10 dígitos)', 'trama-codi' ); ?></label>
			<input id="trama-tel" name="telefono" inputmode="numeric" pattern="[0-9]{10}" maxlength="10" required>
			<button type="submit" class="button"><?php esc_html_e( 'Mandar cobro', 'trama-codi' ); ?></button>
		</form>
	</details>
	<ol class="trama-lista" data-trama="etapas"></ol>
</section>
