<?php
/**
 * Soporte para el checkout de bloques de WooCommerce.
 */

defined( 'ABSPATH' ) || exit;

use Automattic\WooCommerce\Blocks\Payments\Integrations\AbstractPaymentMethodType;

final class Trama_Blocks extends AbstractPaymentMethodType {
	protected $name = 'trama_codi';

	public function initialize() {
		$this->settings = get_option( 'woocommerce_trama_codi_settings', array() );
	}

	public function is_active() {
		$gateways = WC()->payment_gateways() ? WC()->payment_gateways()->payment_gateways() : array();
		return isset( $gateways['trama_codi'] ) && $gateways['trama_codi']->is_available();
	}

	public function get_payment_method_script_handles() {
		wp_register_script( 'trama-codi-blocks', TRAMA_CODI_URL . 'assets/blocks.js', array( 'wc-blocks-registry', 'wc-settings', 'wp-element' ), TRAMA_CODI_VERSION, true );
		return array( 'trama-codi-blocks' );
	}

	public function get_payment_method_data() {
		return array(
			'title'       => isset( $this->settings['title'] ) ? $this->settings['title'] : __( 'Paga con CoDi', 'trama-codi' ),
			'description' => isset( $this->settings['description'] ) ? $this->settings['description'] : '',
			'supports'    => array( 'products' ),
		);
	}
}
