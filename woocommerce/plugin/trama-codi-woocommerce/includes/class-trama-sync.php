<?php
/**
 * Mantiene el pedido de WooCommerce igual que el pedido en el backend.
 * Nunca se marca nada como pagado por un aviso: siempre se vuelve a consultar al backend,
 * que a su vez confirmó el pago con la API de pey.
 */

defined( 'ABSPATH' ) || exit;

class Trama_Sync {
	const ESTADO = 'wc-trama-etapas';

	public static function init() {
		add_action( 'init', array( __CLASS__, 'registrar_estado' ) );
		add_filter( 'wc_order_statuses', array( __CLASS__, 'agregar_estado' ) );
		add_filter( 'woocommerce_valid_order_statuses_for_payment', array( __CLASS__, 'se_puede_pagar' ), 10, 2 );
		add_filter( 'woocommerce_order_is_paid_statuses', array( __CLASS__, 'cuenta_como_pagado' ) );
		add_action( 'rest_api_init', array( __CLASS__, 'rutas' ) );
		add_action( 'wc_ajax_trama_estado', array( __CLASS__, 'ajax_estado' ) );
		add_action( 'wc_ajax_trama_push', array( __CLASS__, 'ajax_push' ) );
		add_action( 'trama_codi_revisar', array( __CLASS__, 'revisar_pendientes' ) );
		if ( ! wp_next_scheduled( 'trama_codi_revisar' ) ) {
			wp_schedule_event( time() + 300, 'hourly', 'trama_codi_revisar' );
		}
	}

	public static function registrar_estado() {
		register_post_status( self::ESTADO, array(
			'label'                     => _x( 'Pago por etapas', 'Estado del pedido', 'trama-codi' ),
			'public'                    => false,
			'exclude_from_search'       => false,
			'show_in_admin_all_list'    => true,
			'show_in_admin_status_list' => true,
			/* translators: %s: número de pedidos */
			'label_count'               => _n_noop( 'Pago por etapas <span class="count">(%s)</span>', 'Pago por etapas <span class="count">(%s)</span>', 'trama-codi' ),
		) );
	}

	public static function agregar_estado( $estados ) {
		$nuevos = array();
		foreach ( $estados as $k => $v ) {
			$nuevos[ $k ] = $v;
			if ( 'wc-pending' === $k ) {
				$nuevos[ self::ESTADO ] = _x( 'Pago por etapas', 'Estado del pedido', 'trama-codi' );
			}
		}
		return $nuevos;
	}

	/** Un pedido con anticipo pagado sigue pudiendo pagar sus etapas siguientes. */
	public static function se_puede_pagar( $estados, $order = null ) {
		$estados[] = 'trama-etapas';
		return $estados;
	}

	/** El anticipo ya es dinero recibido: el pedido cuenta como pagado para reportes y descargas. */
	public static function cuenta_como_pagado( $estados ) {
		$estados[] = 'trama-etapas';
		return $estados;
	}

	public static function es_de_trama( $order ) {
		return $order && 'trama_codi' === $order->get_payment_method() && $order->get_meta( '_trama_ref' );
	}

	/**
	 * Aplica al pedido de WooCommerce lo que dice el backend. Idempotente.
	 *
	 * @param WC_Order $order
	 * @param array    $pedido Respuesta de GET /v1/pedidos/{ref}.
	 */
	public static function aplicar( $order, $pedido ) {
		$order->update_meta_data( '_trama_estado', $pedido );
		$avisadas = (array) $order->get_meta( '_trama_pagadas' );
		$nuevas   = false;
		foreach ( (array) $pedido['etapas'] as $e ) {
			if ( 'pagada' === $e['estado'] && ! in_array( (int) $e['orden'], $avisadas, true ) ) {
				$avisadas[] = (int) $e['orden'];
				$nuevas     = true;
				/* translators: 1: nombre de la etapa, 2: monto */
				$order->add_order_note( sprintf( __( 'Trama: pago recibido con CoDi. %1$s por $%2$s (confirmado con pey).', 'trama-codi' ), $e['nombre'], $e['monto'] ) );
			}
		}
		foreach ( (array) ( isset( $pedido['por_devolver'] ) ? $pedido['por_devolver'] : array() ) as $d ) {
			$clave = '_trama_dev_' . md5( $d['transaccion'] );
			if ( ! $order->get_meta( $clave ) ) {
				$order->update_meta_data( $clave, 1 );
				/* translators: 1: monto, 2: motivo */
				$order->add_order_note( sprintf( __( 'Trama: llegó un pago de $%1$s que no se aplicó (%2$s). Hay que devolverlo desde tu banco.', 'trama-codi' ), $d['monto'], $d['motivo'] ) );
			}
		}
		$order->update_meta_data( '_trama_pagadas', $avisadas );
		$order->save();

		if ( ! $nuevas ) {
			return;
		}
		if ( ! empty( $pedido['liquidado'] ) ) {
			if ( $order->has_status( 'trama-etapas' ) ) {
				$order->set_status( 'pending' ); // payment_complete solo avanza desde estados que necesitan pago
				$order->save();
			}
			$order->payment_complete( $order->get_meta( '_trama_ref' ) );
		} elseif ( ! $order->has_status( 'trama-etapas' ) ) {
			$order->update_status( 'trama-etapas', __( 'Trama: anticipo recibido, faltan etapas por cobrar.', 'trama-codi' ) );
			wc_reduce_stock_levels( $order->get_id() );
		}
	}

	/** Consulta el backend y sincroniza. Regresa el pedido del backend o null. */
	public static function refrescar( $order ) {
		if ( ! self::es_de_trama( $order ) ) {
			return null;
		}
		try {
			$pedido = Trama_Api::desde_ajustes()->pedido( $order->get_meta( '_trama_ref' ) );
		} catch ( Exception $e ) {
			return null;
		}
		self::aplicar( $order, $pedido );
		return $pedido;
	}

	public static function rutas() {
		register_rest_route( 'trama/v1', '/aviso', array(
			'methods'             => 'POST',
			'permission_callback' => '__return_true', // la seguridad es la firma HMAC de abajo
			'callback'            => array( __CLASS__, 'recibir_aviso' ),
		) );
	}

	public static function recibir_aviso( WP_REST_Request $req ) {
		$secreto = get_option( 'trama_codi_aviso_secreto', '' );
		$cuerpo  = $req->get_body();
		$firma   = (string) $req->get_header( 'x-trama-firma' );
		if ( ! $secreto || ! hash_equals( hash_hmac( 'sha256', $cuerpo, $secreto ), $firma ) ) {
			return new WP_REST_Response( array( 'error' => 'firma inválida' ), 401 );
		}
		$datos = json_decode( $cuerpo, true );
		if ( ! is_array( $datos ) || empty( $datos['pedido'] ) || abs( time() - (int) ( isset( $datos['ts'] ) ? $datos['ts'] : 0 ) ) > 600 ) {
			return new WP_REST_Response( array( 'error' => 'aviso inválido' ), 400 );
		}
		$order = wc_get_order( absint( $datos['pedido'] ) );
		if ( ! $order ) {
			return new WP_REST_Response( array( 'error' => 'pedido desconocido' ), 404 );
		}
		self::refrescar( $order );
		return new WP_REST_Response( array( 'ok' => true ), 200 );
	}

	/** El cliente valida el pedido con su order_key, igual que en la página de pago de WooCommerce. */
	private static function pedido_del_cliente() {
		$id    = isset( $_REQUEST['order_id'] ) ? absint( $_REQUEST['order_id'] ) : 0; // phpcs:ignore WordPress.Security.NonceVerification -- autoriza el order_key
		$clave = isset( $_REQUEST['key'] ) ? sanitize_text_field( wp_unslash( $_REQUEST['key'] ) ) : ''; // phpcs:ignore WordPress.Security.NonceVerification
		$order = $id ? wc_get_order( $id ) : null;
		if ( ! $order || ! hash_equals( $order->get_order_key(), $clave ) || ! self::es_de_trama( $order ) ) {
			wp_send_json( array( 'error' => __( 'Pedido no válido.', 'trama-codi' ) ), 403 );
		}
		return $order;
	}

	public static function ajax_estado() {
		$order  = self::pedido_del_cliente();
		$pedido = self::refrescar( $order );
		if ( ! $pedido ) {
			wp_send_json( array( 'error' => __( 'No pudimos consultar el pago. Reintentando…', 'trama-codi' ) ), 502 );
		}
		$actual = null;
		foreach ( $pedido['etapas'] as $e ) {
			if ( 'por_cobrar' === $e['estado'] ) {
				$actual = $e;
				break;
			}
		}
		$cobro = $pedido['cobro_vigente'];
		if ( $actual && ! $cobro ) {
			// El QR venció o todavía no existe: generamos uno nuevo para la etapa actual
			try {
				$cobro = Trama_Api::desde_ajustes()->cobrar( $order->get_meta( '_trama_ref' ) );
			} catch ( Exception $e ) {
				wp_send_json( array( 'error' => $e->getMessage() ), 502 );
			}
		}
		wp_send_json( array(
			'liquidado' => ! empty( $pedido['liquidado'] ),
			'etapas'    => $pedido['etapas'],
			'actual'    => $actual,
			'cobro'     => $cobro,
			'gracias'   => $order->get_checkout_order_received_url(),
		) );
	}

	public static function ajax_push() {
		$order    = self::pedido_del_cliente();
		$telefono = isset( $_POST['telefono'] ) ? preg_replace( '/\D/', '', wp_unslash( $_POST['telefono'] ) ) : ''; // phpcs:ignore WordPress.Security.NonceVerification
		try {
			$cobro = Trama_Api::desde_ajustes()->cobrar( $order->get_meta( '_trama_ref' ), 'push', substr( $telefono, -10 ) );
		} catch ( Exception $e ) {
			wp_send_json( array( 'error' => $e->getMessage() ), 400 );
		}
		wp_send_json( array( 'cobro' => $cobro ) );
	}

	/** Respaldo por si no llegó ningún aviso: revisa los pedidos recientes que siguen esperando pago. */
	public static function revisar_pendientes() {
		$pedidos = wc_get_orders( array(
			'payment_method' => 'trama_codi',
			'status'         => array( 'pending', 'on-hold', 'trama-etapas' ),
			'date_created'   => '>' . ( time() - 30 * DAY_IN_SECONDS ),
			'limit'          => 50,
		) );
		foreach ( $pedidos as $order ) {
			self::refrescar( $order );
		}
	}
}
