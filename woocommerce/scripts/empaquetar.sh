#!/usr/bin/env bash
# Arma el zip del plugin listo para subir en WordPress > Plugins > Añadir nuevo > Subir.
set -euo pipefail
cd "$(dirname "$0")/../plugin"
rm -f ../trama-codi-woocommerce.zip
zip -rq ../trama-codi-woocommerce.zip trama-codi-woocommerce -x '*.DS_Store'
echo "Listo: $(cd .. && pwd)/trama-codi-woocommerce.zip"
