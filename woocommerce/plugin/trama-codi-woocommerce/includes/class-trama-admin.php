<?php
/**
 * Caja "Etapas de cobro" en el pedido: el negocio habilita la siguiente etapa
 * y el cliente recibe un correo con el enlace para pagarla con CoDi.
 */

defined( 'ABSPATH' ) || exit;

class Trama_Admin {

	public static function init() {
		add_action( 'add_meta_boxes', array( __CLASS__, 'caja' ) );
		add_action( 'admin_post_trama_habilitar', array( __CLASS__, 'habilitar' ) );
		add_action( 'admin_notices', array( __CLASS__, 'avisos' ) );
		add_filter( 'plugin_action_links_' . plugin_basename( TRAMA_CODI_FILE ), array( __CLASS__, 'enlace_ajustes' ) );
	}

	public static function enlace_ajustes( $links ) {
		array_unshift( $links, '<a href="' . esc_url( admin_url( 'admin.php?page=wc-settings&tab=checkout&section=trama_codi' ) ) . '">' . esc_html__( 'Ajustes', 'trama-codi' ) . '</a>' );
		return $links;
	}

	public static function caja() {
		$pantalla = function_exists( 'wc_get_page_screen_id' ) ? wc_get_page_screen_id( 'shop-order' ) : 'shop_order';
		add_meta_box( 'trama-etapas', __( 'Etapas de cobro (CoDi)', 'trama-codi' ), array( __CLASS__, 'pintar' ), $pantalla, 'side', 'high' );
	}

	public static function pintar( $post_u_order ) {
		$order = $post_u_order instanceof WC_Order ? $post_u_order : wc_get_order( $post_u_order->ID );
		if ( ! Trama_Sync::es_de_trama( $order ) ) {
			echo '<p>' . esc_html__( 'Este pedido no se cobró con Trama.', 'trama-codi' ) . '</p>';
			return;
		}
		$pedido = Trama_Sync::refrescar( $order );
		if ( ! $pedido ) {
			$pedido = $order->get_meta( '_trama_estado' );
			echo '<p><em>' . esc_html__( 'No pude consultar el backend; muestro lo último que sé.', 'trama-codi' ) . '</em></p>';
		}
		if ( ! is_array( $pedido ) || empty( $pedido['etapas'] ) ) {
			return;
		}
		/* translators: 1: pagado, 2: total */
		echo '<p><strong>' . esc_html( sprintf( __( 'Pagado $%1$s de $%2$s', 'trama-codi' ), number_format( (float) $pedido['pagado'], 2 ), number_format( (float) $pedido['total'], 2 ) ) ) . '</strong></p><ol>';
		$siguiente = null;
		$hay_por_cobrar = false;
		foreach ( $pedido['etapas'] as $e ) {
			$etiqueta = array(
				'pagada'     => __( 'pagada', 'trama-codi' ),
				'por_cobrar' => __( 'esperando pago', 'trama-codi' ),
				'pendiente'  => __( 'pendiente', 'trama-codi' ),
			);
			echo '<li>' . esc_html( $e['nombre'] . ' · $' . number_format( (float) $e['monto'], 2 ) . ' · ' . ( isset( $etiqueta[ $e['estado'] ] ) ? $etiqueta[ $e['estado'] ] : $e['estado'] ) ) . '</li>';
			$hay_por_cobrar = $hay_por_cobrar || 'por_cobrar' === $e['estado'];
			if ( ! $siguiente && 'pendiente' === $e['estado'] ) {
				$siguiente = $e;
			}
		}
		echo '</ol>';
		if ( $siguiente && ! $hay_por_cobrar ) {
			$url = wp_nonce_url( admin_url( 'admin-post.php?action=trama_habilitar&order=' . $order->get_id() . '&etapa=' . (int) $siguiente['orden'] ), 'trama_habilitar_' . $order->get_id() );
			/* translators: %s: nombre de la etapa */
			echo '<p><a class="button button-primary" href="' . esc_url( $url ) . '">' . esc_html( sprintf( __( 'Cobrar %s', 'trama-codi' ), $siguiente['nombre'] ) ) . '</a></p>';
			echo '<p class="description">' . esc_html__( 'Le mandamos al cliente un correo con el enlace para pagar con CoDi.', 'trama-codi' ) . '</p>';
		} elseif ( $hay_por_cobrar ) {
			echo '<p><a href="' . esc_url( $order->get_checkout_payment_url( true ) ) . '" target="_blank" rel="noopener">' . esc_html__( 'Enlace de pago para el cliente', 'trama-codi' ) . '</a></p>';
		}
	}

	public static function habilitar() {
		$id    = isset( $_GET['order'] ) ? absint( $_GET['order'] ) : 0;
		$orden = isset( $_GET['etapa'] ) ? absint( $_GET['etapa'] ) : 0;
		check_admin_referer( 'trama_habilitar_' . $id );
		$order = wc_get_order( $id );
		if ( ! $order || ! current_user_can( 'edit_shop_orders' ) || ! Trama_Sync::es_de_trama( $order ) ) {
			wp_die( esc_html__( 'No tienes permiso para esto.', 'trama-codi' ) );
		}
		$aviso = 'ok';
		try {
			$pedido = Trama_Api::desde_ajustes()->habilitar_etapa( $order->get_meta( '_trama_ref' ), $orden );
			Trama_Sync::aplicar( $order, $pedido );
			$etapa = null;
			foreach ( $pedido['etapas'] as $e ) {
				if ( (int) $e['orden'] === $orden ) {
					$etapa = $e;
				}
			}
			self::correo_etapa( $order, $etapa );
			/* translators: %s: etapa */
			$order->add_order_note( sprintf( __( 'Trama: se habilitó el cobro de %s y se envió el enlace al cliente.', 'trama-codi' ), $etapa['nombre'] ) );
		} catch ( Exception $e ) {
			$aviso = rawurlencode( $e->getMessage() );
		}
		wp_safe_redirect( add_query_arg( 'trama_aviso', $aviso, $order->get_edit_order_url() ) );
		exit;
	}

	private static function correo_etapa( $order, $etapa ) {
		$mailer = WC()->mailer();
		/* translators: 1: tienda, 2: etapa */
		$asunto = sprintf( __( '%1$s: ya puedes pagar %2$s', 'trama-codi' ), get_bloginfo( 'name' ), $etapa['nombre'] );
		$cuerpo = '<p>' . esc_html( sprintf(
			/* translators: 1: nombre, 2: etapa, 3: pedido, 4: monto */
			__( 'Hola %1$s, tu pedido #%3$s avanzó y ya toca pagar %2$s por $%4$s.', 'trama-codi' ),
			$order->get_billing_first_name(), $etapa['nombre'], $order->get_order_number(), number_format( (float) $etapa['monto'], 2 )
		) ) . '</p><p><a href="' . esc_url( $order->get_checkout_payment_url( true ) ) . '">' . esc_html__( 'Pagar con CoDi', 'trama-codi' ) . '</a></p>';
		$mailer->send( $order->get_billing_email(), $asunto, $mailer->wrap_message( $asunto, $cuerpo ) );
	}

	public static function avisos() {
		if ( empty( $_GET['trama_aviso'] ) ) { // phpcs:ignore WordPress.Security.NonceVerification
			return;
		}
		$aviso = sanitize_text_field( wp_unslash( $_GET['trama_aviso'] ) ); // phpcs:ignore WordPress.Security.NonceVerification
		if ( 'ok' === $aviso ) {
			echo '<div class="notice notice-success is-dismissible"><p>' . esc_html__( 'Trama: etapa habilitada y correo enviado al cliente.', 'trama-codi' ) . '</p></div>';
		} else {
			echo '<div class="notice notice-error is-dismissible"><p>' . esc_html( 'Trama: ' . $aviso ) . '</p></div>';
		}
	}
}
