<?php
/**
 * Pruebas del plugin. Las de integración necesitan el backend local:
 *   python backend/dev/servidor_local.py   y luego   php plugin/tests/run.php
 */
require __DIR__ . '/bootstrap.php';

echo "Planes de etapas\n";
$plan = Trama_Etapas::parsear( 'Anticipo:30, Avance de producción:40, Liquidación:30' );
revisar( 3 === count( $plan ) && 'Avance de producción' === $plan[1]['nombre'], 'lee nombre:porcentaje' );
revisar( array() === Trama_Etapas::parsear( 'Anticipo:30, Resto:60' ), 'rechaza planes que no suman 100' );
revisar( array() === Trama_Etapas::parsear( 'Anticipo, Resto:100' ), 'rechaza etapas sin porcentaje' );
revisar( array() === Trama_Etapas::parsear( 'a:10,b:10,c:10,d:10,e:10,f:10,g:40' ), 'máximo 6 etapas' );
$m = Trama_Etapas::montos( '1000.01', Trama_Etapas::parsear( 'A:33.33, B:33.33, C:33.34' ) );
$suma = array_sum( array_map( function ( $e ) { return round( $e['monto'] * 100 ); }, $m ) );
revisar( 100001 == $suma, 'los montos siempre suman el total (redondeo en la última etapa)' );
revisar( '333.30' === $m[0]['monto'], 'reparte en centavos' );
// Carrito: mesa por etapas ($10,000) + sillas normales ($2,000) + envío ($500)
$mix = Trama_Etapas::repartir( '12500.00', '10000.00', Trama_Etapas::parsear( 'Anticipo:30, Avance:40, Liquidación:30' ) );
revisar( array( '5500.00', '4000.00', '3000.00' ) === array_column( $mix, 'monto' ), 'en carrito mixto solo se reparte lo que va por etapas; lo demás va en el anticipo' );

$url = getenv( 'TRAMA_BACKEND' ) ?: 'http://127.0.0.1:8787';
$sano = @file_get_contents( $url . '/v1/salud' );
if ( ! $sano ) {
	echo "\n(Sin backend local en $url: me salto las pruebas de integración)\n";
	exit( $GLOBALS['fallas'] ? 1 : 0 );
}

echo "\nIntegración con el backend local\n";
$r = ( new Trama_Api( $url ) )->registrar_tienda( 'Carpintería Nogal', 'sk_prueba', 'whsec_' . base64_encode( random_bytes( 24 ) ), '' );
revisar( ! empty( $r['token'] ) && ! empty( $r['webhook_url'] ), 'registra la tienda y recibe token y URL de webhook' );
update_option( 'woocommerce_trama_codi_settings', array( 'api_url' => $url ) );
update_option( 'trama_codi_token', $r['token'] );
$api = Trama_Api::desde_ajustes();

$ref   = (string) random_int( 1000, 999999 );
$order = new WC_Order( (int) $ref );
$order->update_meta_data( '_trama_ref', $ref );
$etapas = Trama_Etapas::montos( '12000.00', Trama_Etapas::parsear( 'Anticipo:30, Avance:40, Liquidación:30' ) );
$p = $api->crear_pedido( $ref, '12000.00', $etapas );
revisar( 'por_cobrar' === $p['etapas'][0]['estado'] && '3600.00' === $p['etapas'][0]['monto'], 'crea el pedido por etapas en el backend' );

function pagar_actual( $api, $url, $ref ) {
	$c = $api->cobrar( $ref );
	$ch = curl_init( $url . '/dev/pagar/' . $c['id'] );
	curl_setopt_array( $ch, array( CURLOPT_POST => true, CURLOPT_RETURNTRANSFER => true ) );
	return json_decode( curl_exec( $ch ), true );
}

$c1 = $api->cobrar( $ref );
$c2 = $api->cobrar( $ref );
revisar( $c1['id'] === $c2['id'] && ! empty( $c1['qr_image'] ), 'genera QR y no lo duplica' );

$w = pagar_actual( $api, $url, $ref );
revisar( 'pagado' === $w['resultado'], 'el webhook firmado aplica el anticipo' );
Trama_Sync::aplicar( $order, $api->pedido( $ref ) );
revisar( 'trama-etapas' === $order->estado && null === $order->completado, 'el pedido pasa a "Pago por etapas"' );
revisar( 1 === count( $order->notas ), 'deja una nota del anticipo' );
Trama_Sync::aplicar( $order, $api->pedido( $ref ) );
revisar( 1 === count( $order->notas ), 'sincronizar dos veces no duplica notas' );

try {
	$api->cobrar( $ref );
	revisar( false, 'no deja cobrar la etapa 2 sin habilitarla' );
} catch ( Exception $e ) {
	revisar( 409 === $e->getCode(), 'no deja cobrar la etapa 2 sin habilitarla' );
}
foreach ( array( 2, 3 ) as $n ) {
	$api->habilitar_etapa( $ref, $n );
	pagar_actual( $api, $url, $ref );
	Trama_Sync::aplicar( $order, $api->pedido( $ref ) );
}
revisar( 'processing' === $order->estado && $ref === $order->completado, 'al liquidar llama a payment_complete' );
revisar( 3 === count( $order->notas ), 'una nota por etapa pagada' );

echo $GLOBALS['fallas'] ? "\n{$GLOBALS['fallas']} pruebas fallaron\n" : "\nTodo bien\n";
exit( $GLOBALS['fallas'] ? 1 : 0 );
