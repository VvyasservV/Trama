<?php
/**
 * Lo mínimo de WordPress y WooCommerce para probar el plugin sin instalarlos.
 */
define( 'ABSPATH', __DIR__ );
define( 'DAY_IN_SECONDS', 86400 );
$GLOBALS['opciones'] = array();

function __( $t ) { return $t; }
function _x( $t ) { return $t; }
function esc_html( $t ) { return htmlspecialchars( (string) $t ); }
function esc_html__( $t ) { return $t; }
function untrailingslashit( $s ) { return rtrim( $s, '/\\' ); }
function absint( $n ) { return abs( (int) $n ); }
function wp_json_encode( $d ) { return json_encode( $d ); }
function is_wp_error( $x ) { return $x instanceof WP_Error; }
function get_option( $k, $def = false ) { return array_key_exists( $k, $GLOBALS['opciones'] ) ? $GLOBALS['opciones'][ $k ] : $def; }
function update_option( $k, $v ) { $GLOBALS['opciones'][ $k ] = $v; return true; }
function wc_reduce_stock_levels( $id ) { $GLOBALS['stock_reducido'][] = $id; }
class WP_Error {}

function wp_remote_request( $url, $args ) {
	$ch = curl_init( $url );
	$h  = array();
	foreach ( $args['headers'] as $k => $v ) {
		$h[] = "$k: $v";
	}
	curl_setopt_array( $ch, array(
		CURLOPT_CUSTOMREQUEST  => $args['method'],
		CURLOPT_HTTPHEADER     => $h,
		CURLOPT_RETURNTRANSFER => true,
		CURLOPT_POSTFIELDS     => isset( $args['body'] ) ? $args['body'] : null,
	) );
	$cuerpo = curl_exec( $ch );
	if ( false === $cuerpo ) {
		return new WP_Error();
	}
	return array( 'code' => curl_getinfo( $ch, CURLINFO_HTTP_CODE ), 'body' => $cuerpo );
}
function wp_remote_retrieve_response_code( $r ) { return $r['code']; }
function wp_remote_retrieve_body( $r ) { return $r['body']; }

/** Pedido falso con lo que usa Trama_Sync. */
class WC_Order {
	public $meta = array(), $notas = array(), $estado = 'pending', $completado = null, $id;
	public function __construct( $id ) { $this->id = $id; }
	public function get_id() { return $this->id; }
	public function get_meta( $k ) { return isset( $this->meta[ $k ] ) ? $this->meta[ $k ] : ''; }
	public function update_meta_data( $k, $v ) { $this->meta[ $k ] = $v; }
	public function add_order_note( $n ) { $this->notas[] = $n; }
	public function save() {}
	public function get_payment_method() { return 'trama_codi'; }
	public function has_status( $s ) { return $this->estado === $s; }
	public function set_status( $s ) { $this->estado = $s; }
	public function update_status( $s ) { $this->estado = $s; }
	public function payment_complete( $tx ) { $this->completado = $tx; $this->estado = 'processing'; }
}

$base = dirname( __DIR__ ) . '/trama-codi-woocommerce/includes/';
require $base . 'class-trama-api.php';
require $base . 'class-trama-etapas.php';
require $base . 'class-trama-sync.php';

$GLOBALS['fallas'] = 0;
function revisar( $cond, $que ) {
	echo ( $cond ? "  ok   " : "  FALLA " ) . $que . "\n";
	if ( ! $cond ) {
		$GLOBALS['fallas']++;
	}
}
