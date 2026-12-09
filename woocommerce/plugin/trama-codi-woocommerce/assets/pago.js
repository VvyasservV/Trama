/* Página de pago de Trama: muestra el QR de la etapa actual y consulta hasta que llegue el pago. */
(function () {
	'use strict';
	var cfg = window.TramaCoDi;
	var raiz = document.getElementById('trama-pago');
	if (!cfg || !raiz) { return; }
	var $ = function (n) { return raiz.querySelector('[data-trama="' + n + '"]'); };
	var t = cfg.textos;
	var cobroActual = null;
	var espera = 3000;
	var timer = null;

	function pesos(v) {
		return '$' + Number(v).toLocaleString('es-MX', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
	}

	function pedir(url, datos) {
		var cuerpo = new URLSearchParams(Object.assign({ order_id: cfg.orderId, key: cfg.key }, datos || {}));
		return fetch(url, { method: 'POST', body: cuerpo, credentials: 'same-origin' }).then(function (r) {
			return r.json().then(function (j) { if (!r.ok) { throw new Error(j.error || 'Error'); } return j; });
		});
	}

	function pintarQr(cobro) {
		if (!cobro || (cobroActual && cobroActual.id === cobro.id)) { return; }
		cobroActual = cobro;
		var caja = $('qr');
		caja.innerHTML = '';
		if (cobro.metodo === 'push') {
			caja.textContent = t.enviado;
			return;
		}
		if (cobro.qr_image) {
			var img = document.createElement('img');
			img.width = 240; img.height = 240;
			img.alt = 'Código QR CoDi para pagar';
			img.src = cobro.qr_image.indexOf('data:') === 0 ? cobro.qr_image : 'data:image/png;base64,' + cobro.qr_image;
			caja.appendChild(img);
		} else if (cobro.qr_string) {
			var pre = document.createElement('code');
			pre.textContent = cobro.qr_string;
			caja.appendChild(pre);
		}
		var vence = new Date(cobro.expira);
		if (!isNaN(vence)) {
			var p = document.createElement('small');
			p.textContent = t.vence + ' ' + vence.toLocaleTimeString('es-MX', { hour: '2-digit', minute: '2-digit' });
			caja.appendChild(p);
		}
	}

	function pintarEtapas(etapas) {
		var lista = $('etapas');
		lista.innerHTML = '';
		if (!etapas || etapas.length < 2) { return; }
		etapas.forEach(function (e) {
			var li = document.createElement('li');
			li.className = 'trama-' + e.estado;
			li.textContent = e.nombre + ' · ' + pesos(e.monto);
			lista.appendChild(li);
		});
	}

	function revisar() {
		pedir(cfg.estadoUrl).then(function (r) {
			pintarEtapas(r.etapas);
			if (!r.actual) {
				raiz.classList.add('trama-listo');
				$('qr').innerHTML = '<span class="trama-palomita" aria-hidden="true">✓</span>';
				$('estado').textContent = t.pagado + (r.liquidado ? '' : ' ' + t.siguiente);
				$('etapa').textContent = '';
				if (r.liquidado) { setTimeout(function () { window.location.href = r.gracias; }, 2500); }
				return;
			}
			$('etapa').textContent = r.actual.nombre + ' · ' + pesos(Number(r.actual.monto) - Number(r.actual.pagado));
			$('estado').textContent = t.esperando;
			pintarQr(r.cobro);
			espera = 3000;
			timer = setTimeout(revisar, espera);
		}).catch(function (err) {
			$('estado').textContent = err.message;
			espera = Math.min(espera * 2, 30000);
			timer = setTimeout(revisar, espera);
		});
	}

	$('push').addEventListener('submit', function (ev) {
		ev.preventDefault();
		var tel = ev.target.telefono.value.replace(/\D/g, '');
		pedir(cfg.pushUrl, { telefono: tel }).then(function (r) {
			cobroActual = null;
			pintarQr(r.cobro);
		}).catch(function (err) { $('estado').textContent = err.message; });
	});

	document.addEventListener('visibilitychange', function () {
		if (!document.hidden && !raiz.classList.contains('trama-listo')) { clearTimeout(timer); revisar(); }
	});
	revisar();
}());
