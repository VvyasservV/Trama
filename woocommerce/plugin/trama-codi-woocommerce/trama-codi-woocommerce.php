<?php
/**
 * Plugin Name:       Trama: Paga con CoDi
 * Plugin URI:        https://github.com/VvyasservV/Trama
 * Description:       Cobra tus pedidos de WooCommerce con CoDi (sin comisión) usando la API de pey. Incluye cobro por etapas: anticipo, avance y liquidación.
 * Version:           0.1.0
 * Author:            Yasser Cruz Miranda
 * Requires at least: 6.0
 * Requires PHP:      7.4
 * WC requires at least: 8.0
 * Text Domain:       trama-codi
 * License:           GPL-2.0-or-later
 */

defined( 'ABSPATH' ) || exit;

define( 'TRAMA_CODI_VERSION', '0.1.0' );
define( 'TRAMA_CODI_FILE', __FILE__ );
define( 'TRAMA_CODI_DIR', plugin_dir_path( __FILE__ ) );
define( 'TRAMA_CODI_URL', plugin_dir_url( __FILE__ ) );

// Compatible con HPOS (tablas de pedidos nuevas) y con el checkout de bloques
add_action( 'before_woocommerce_init', function () {
	if ( class_exists( '\Automattic\WooCommerce\Utilities\FeaturesUtil' ) ) {
		\Automattic\WooCommerce\Utilities\FeaturesUtil::declare_compatibility( 'custom_order_tables', __FILE__, true );
		\Automattic\WooCommerce\Utilities\FeaturesUtil::declare_compatibility( 'cart_checkout_blocks', __FILE__, true );
	}
} );

add_action( 'plugins_loaded', function () {
	if ( ! class_exists( 'WC_Payment_Gateway' ) ) {
		add_action( 'admin_notices', function () {
			echo '<div class="notice notice-error"><p>' . esc_html__( 'Trama: Paga con CoDi necesita WooCommerce activo.', 'trama-codi' ) . '</p></div>';
		} );
		return;
	}
	require_once TRAMA_CODI_DIR . 'includes/class-trama-api.php';
	require_once TRAMA_CODI_DIR . 'includes/class-trama-etapas.php';
	require_once TRAMA_CODI_DIR . 'includes/class-trama-sync.php';
	require_once TRAMA_CODI_DIR . 'includes/class-trama-gateway.php';
	require_once TRAMA_CODI_DIR . 'includes/class-trama-admin.php';

	add_filter( 'woocommerce_payment_gateways', function ( $gateways ) {
		$gateways[] = 'Trama_Gateway';
		return $gateways;
	} );

	Trama_Etapas::init();
	Trama_Sync::init();
	Trama_Admin::init();
} );

add_action( 'woocommerce_blocks_loaded', function () {
	if ( ! class_exists( '\Automattic\WooCommerce\Blocks\Payments\Integrations\AbstractPaymentMethodType' ) ) {
		return;
	}
	require_once TRAMA_CODI_DIR . 'includes/class-trama-blocks.php';
	add_action( 'woocommerce_blocks_payment_method_type_registration', function ( $registry ) {
		$registry->register( new Trama_Blocks() );
	} );
} );
