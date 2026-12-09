<?php
/**
 * Pasarela "Paga con CoDi".
 */

defined( 'ABSPATH' ) || exit;

class Trama_Gateway extends WC_Payment_Gateway {

	public function __construct() {
		$this->id                 = 'trama_codi';
		$this->method_title       = __( 'Trama: Paga con CoDi', 'trama-codi' );
		$this->method_description = __( 'Cobra con CoDi desde la app de tu banco, sin comisión, con la API de pey. Puedes cobrar por etapas: anticipo, avance y liquidación.', 'trama-codi' );
		$this->has_fields         = false;
		$this->supports           = array( 'products' );
		$this->icon               = TRAMA_CODI_URL . 'assets/codi.svg';

		$this->init_form_fields();
		$this->init_settings();
		$this->title       = $this->get_option( 'title' );
		$this->description = $this->get_option( 'description' );

		add_action( 'woocommerce_update_options_payment_gateways_' . $this->id, array( $this, 'process_admin_options' ) );
		add_action( 'woocommerce_receipt_' . $this->id, array( $this, 'pagina_de_pago' ) );
		add_action( 'woocommerce_thankyou_' . $this->id, array( $this, 'pagina_gracias' ) );
	}

	public function init_form_fields() {
		$token = get_option( 'trama_codi_token', '' );
		$this->form_fields = array(
			'enabled'        => array(
				'title'   => __( 'Activar', 'trama-codi' ),
				'type'    => 'checkbox',
				'label'   => __( 'Aceptar pagos con CoDi', 'trama-codi' ),
				'default' => 'no',
			),
			'title'          => array(
				'title'   => __( 'Título', 'trama-codi' ),
				'type'    => 'text',
				'default' => __( 'Paga con CoDi (sin comisión)', 'trama-codi' ),
			),
			'description'    => array(
				'title'   => __( 'Descripción', 'trama-codi' ),
				'type'    => 'textarea',
				'default' => __( 'Escanea un QR con la app de tu banco y paga al instante. Sin tarjeta y sin comisiones.', 'trama-codi' ),
			),
			'api_url'        => array(
				'title'       => __( 'URL del backend de Trama', 'trama-codi' ),
				'type'        => 'text',
				'description' => __( 'La salida UrlApi de "cdk deploy" (ej. https://xxxx.execute-api.us-east-1.amazonaws.com).', 'trama-codi' ),
			),
			'codigo_registro' => array(
				'title'       => __( 'Código de registro', 'trama-codi' ),
				'type'        => 'password',
				'description' => __( 'Solo si tu backend lo pide (cdk deploy -c codigo_registro=...). Se usa una vez para conectar la tienda.', 'trama-codi' ),
				'default'     => '',
			),
			'pey_api_key'    => array(
				'title'       => __( 'API key de pey', 'trama-codi' ),
				'type'        => 'password',
				'description' => $token
					? __( 'Ya está guardada (cifrada en AWS, no aquí). Escribe una nueva solo si la quieres cambiar.', 'trama-codi' )
					: __( 'De portal.pey.mx > Desarrollador. Se manda cifrada al backend y no se guarda en WordPress.', 'trama-codi' ),
				'default'     => '',
			),
			'webhook_secret' => array(
				'title'       => __( 'Secreto del webhook de pey', 'trama-codi' ),
				'type'        => 'password',
				'description' => $this->texto_webhook(),
				'default'     => '',
			),
			'plan_default'   => array(
				'title'       => __( 'Plan de etapas general', 'trama-codi' ),
				'type'        => 'text',
				'default'     => Trama_Etapas::PLAN_DEFAULT,
				'description' => __( 'Para productos marcados "Cobrar por etapas" sin plan propio. Nombre:porcentaje, deben sumar 100.', 'trama-codi' ),
			),
		);
	}

	private function texto_webhook() {
		$url = get_option( 'trama_codi_webhook_url', '' );
		if ( ! $url ) {
			return __( 'El whsec_... que te da pey al crear el webhook. Primero guarda la API key para obtener la URL del webhook.', 'trama-codi' );
		}
		/* translators: %s: URL del webhook */
		return sprintf( __( 'En portal.pey.mx crea un webhook con esta URL y pega aquí su secreto: %s', 'trama-codi' ), '<code>' . esc_html( $url ) . '</code>' );
	}

	/**
	 * Al guardar: la primera vez registra la tienda en el backend; después solo actualiza llaves.
	 * Las llaves de pey nunca se quedan en la base de datos de WordPress.
	 */
	public function process_admin_options() {
		$ok = parent::process_admin_options();
		$key    = trim( (string) $this->get_option( 'pey_api_key' ) );
		$secret = trim( (string) $this->get_option( 'webhook_secret' ) );
		$this->update_option( 'pey_api_key', '' );
		$this->update_option( 'webhook_secret', '' );
		$codigo = trim( (string) $this->get_option( 'codigo_registro' ) );
		$this->update_option( 'codigo_registro', '' );
		$plan = $this->get_option( 'plan_default' );
		if ( $plan && ! Trama_Etapas::parsear( $plan ) ) {
			WC_Admin_Settings::add_error( __( 'Trama: el plan de etapas general no es válido, regresé al de 30/40/30.', 'trama-codi' ) );
			$this->update_option( 'plan_default', Trama_Etapas::PLAN_DEFAULT );
		}
		if ( ! $this->get_option( 'api_url' ) || ( ! $key && ! $secret ) ) {
			return $ok;
		}
		$aviso = rest_url( 'trama/v1/aviso' );
		$aviso = 0 === strpos( $aviso, 'https://' ) ? $aviso : '';
		try {
			if ( ! get_option( 'trama_codi_token' ) ) {
				if ( ! $key ) {
					throw new Exception( __( 'Primero escribe la API key de pey.', 'trama-codi' ) );
				}
				$r = ( new Trama_Api( $this->get_option( 'api_url' ) ) )->registrar_tienda( get_bloginfo( 'name' ), $key, $secret, $aviso, $codigo );
				update_option( 'trama_codi_token', $r['token'], false );
				update_option( 'trama_codi_aviso_secreto', $r['aviso_secreto'], false );
				update_option( 'trama_codi_webhook_url', $r['webhook_url'], false );
				WC_Admin_Settings::add_message( __( 'Trama: tienda conectada. Ahora crea el webhook en pey con la URL que aparece abajo.', 'trama-codi' ) );
			} else {
				$cambios = array( 'aviso_url' => $aviso );
				if ( $key ) {
					$cambios['pey_api_key'] = $key;
				}
				if ( $secret ) {
					$cambios['webhook_secret'] = $secret;
				}
				$r = Trama_Api::desde_ajustes()->actualizar_tienda( $cambios );
				update_option( 'trama_codi_webhook_url', $r['webhook_url'], false );
				WC_Admin_Settings::add_message( __( 'Trama: llaves actualizadas.', 'trama-codi' ) );
			}
		} catch ( Exception $e ) {
			/* translators: %s: error */
			WC_Admin_Settings::add_error( sprintf( __( 'Trama: %s', 'trama-codi' ), $e->getMessage() ) );
		}
		$this->init_form_fields();
		return $ok;
	}

	public function is_available() {
		if ( ! parent::is_available() || 'MXN' !== get_woocommerce_currency() ) {
			return false;
		}
		return Trama_Api::desde_ajustes()->listo();
	}

	public function process_payment( $order_id ) {
		$order = wc_get_order( $order_id );
		$total  = $order->get_total();
		$etapas = Trama_Etapas::etapas_de_pedido( $order );
		try {
			Trama_Api::desde_ajustes()->crear_pedido( $order->get_id(), number_format( (float) $total, 2, '.', '' ), $etapas, get_bloginfo( 'name' ) );
		} catch ( Exception $e ) {
			wc_add_notice( $e->getMessage(), 'error' );
			return array( 'result' => 'failure' );
		}
		$order->update_meta_data( '_trama_ref', (string) $order->get_id() );
		$order->update_meta_data( '_trama_por_etapas', $etapas ? 'yes' : 'no' );
		$order->save();
		if ( $etapas ) {
			/* translators: %s: etapas */
			$order->add_order_note( sprintf( __( 'Trama: se cobrará por etapas: %s.', 'trama-codi' ), implode( ', ', array_map( function ( $e ) {
				return $e['nombre'] . ' $' . $e['monto'];
			}, $etapas ) ) ) );
		}
		WC()->cart->empty_cart();
		return array(
			'result'   => 'success',
			'redirect' => $order->get_checkout_payment_url( true ),
		);
	}

	/** Página con el QR de la etapa actual. Se usa al comprar y para cada etapa siguiente. */
	public function pagina_de_pago( $order_id ) {
		$order = wc_get_order( $order_id );
		if ( ! Trama_Sync::es_de_trama( $order ) ) {
			return;
		}
		wp_enqueue_style( 'trama-codi', TRAMA_CODI_URL . 'assets/trama.css', array(), TRAMA_CODI_VERSION );
		wp_enqueue_script( 'trama-codi', TRAMA_CODI_URL . 'assets/pago.js', array(), TRAMA_CODI_VERSION, true );
		wp_localize_script( 'trama-codi', 'TramaCoDi', array(
			'estadoUrl' => WC_AJAX::get_endpoint( 'trama_estado' ),
			'pushUrl'   => WC_AJAX::get_endpoint( 'trama_push' ),
			'orderId'   => $order->get_id(),
			'key'       => $order->get_order_key(),
			'textos'    => array(
				'esperando' => __( 'Esperando tu pago…', 'trama-codi' ),
				'pagado'    => __( '¡Pago recibido!', 'trama-codi' ),
				'siguiente' => __( 'Te avisaremos cuando toque la siguiente etapa.', 'trama-codi' ),
				'enviado'   => __( 'Listo, revisa la app de tu banco para aceptar el cobro.', 'trama-codi' ),
				'vence'     => __( 'El QR vence a las', 'trama-codi' ),
			),
		) );
		include TRAMA_CODI_DIR . 'includes/vista-pago.php';
	}

	public function pagina_gracias( $order_id ) {
		$order  = wc_get_order( $order_id );
		$pedido = Trama_Sync::refrescar( $order );
		if ( ! $pedido || empty( $pedido['etapas'] ) || count( $pedido['etapas'] ) < 2 ) {
			return;
		}
		echo '<section class="trama-resumen"><h2>' . esc_html__( 'Tus etapas de pago', 'trama-codi' ) . '</h2><ol>';
		foreach ( $pedido['etapas'] as $e ) {
			$estado = 'pagada' === $e['estado'] ? __( 'pagada', 'trama-codi' ) : ( 'por_cobrar' === $e['estado'] ? __( 'por pagar', 'trama-codi' ) : __( 'más adelante', 'trama-codi' ) );
			echo '<li>' . esc_html( $e['nombre'] . ' · $' . number_format( (float) $e['monto'], 2 ) . ' · ' . $estado ) . '</li>';
		}
		echo '</ol><p>' . esc_html__( 'Cuando toque la siguiente etapa te mandaremos un correo con el enlace para pagarla con CoDi.', 'trama-codi' ) . '</p></section>';
	}
}
