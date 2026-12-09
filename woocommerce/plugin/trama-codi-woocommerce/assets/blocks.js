/* Registra "Paga con CoDi" en el checkout de bloques sin paso de compilación. */
(function () {
	var reg = window.wc && window.wc.wcBlocksRegistry;
	var datos = window.wc && window.wc.wcSettings ? window.wc.wcSettings.getSetting('trama_codi_data', {}) : {};
	if (!reg || !window.wp || !window.wp.element) { return; }
	var el = window.wp.element.createElement;
	var titulo = datos.title || 'Paga con CoDi';
	var Contenido = function () { return el('p', null, datos.description || ''); };
	reg.registerPaymentMethod({
		name: 'trama_codi',
		label: el('span', null, titulo),
		ariaLabel: titulo,
		content: el(Contenido),
		edit: el(Contenido),
		canMakePayment: function () { return true; },
		supports: { features: datos.supports || ['products'] }
	});
}());
