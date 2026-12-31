#!/usr/bin/env bash
# Respaldo cifrado de la base de Trama.
#
#   scripts/respaldo.sh crear                 guarda respaldos/trama-FECHA.dump.gpg
#   scripts/respaldo.sh probar ARCHIVO        lo restaura en una base temporal y cuenta filas
#   scripts/respaldo.sh restaurar ARCHIVO     lo restaura en DATABASE_URL, que debe estar vacía
#
# Variables: DATABASE_URL (la URL externa de la base) y RESPALDO_CLAVE (con ella se cifra).
# Sin RESPALDO_CLAVE no se puede abrir el archivo. Guárdala fuera de este equipo, junto con
# FERNET_KEY: las CLABE y las llaves de pey siguen cifradas dentro del respaldo.
#
# Necesita gpg y Docker o Podman. Usa las herramientas de la misma versión que el servidor.
# shellcheck disable=SC2016  # las comillas simples son a propósito: se expanden dentro del contenedor
set -euo pipefail
umask 077

PG_IMAGEN=docker.io/library/postgres:18-alpine
MOTOR="$(command -v podman || command -v docker)" || { echo "Falta Docker o Podman" >&2; exit 1; }
CONTAR="SELECT format('SELECT %L AS tabla, count(*) FROM %I', tablename, tablename)
        FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename \gexec"

falta() { echo "Falta $1" >&2; exit 1; }
# Las variables se pasan por nombre para que los secretos no aparezcan en la lista de procesos
pg() { "$MOTOR" run --rm -i --network host -e DATABASE_URL "$PG_IMAGEN" sh -c "$1"; }
usar_version_del_servidor() {
  local num
  num="$(pg 'psql -XAt -c "SHOW server_version_num" "$DATABASE_URL"')"
  PG_IMAGEN="docker.io/library/postgres:$((num / 10000))-alpine"
}
descifrar() { gpg --batch --quiet --pinentry-mode loopback --passphrase-fd 3 --decrypt "$1" 3<<<"$RESPALDO_CLAVE"; }

[ -n "${RESPALDO_CLAVE:-}" ] || falta RESPALDO_CLAVE
export DATABASE_URL="${DATABASE_URL:-}"

case "${1:-}" in
  crear)
    [ -n "$DATABASE_URL" ] || falta DATABASE_URL
    usar_version_del_servidor
    mkdir -p respaldos
    destino="respaldos/trama-$(date +%Y%m%d-%H%M%S).dump.gpg"
    trap 'rm -f "$destino.parcial"' EXIT
    pg 'pg_dump --format=custom --no-owner --no-privileges --dbname="$DATABASE_URL"' |
      gpg --batch --quiet --pinentry-mode loopback --passphrase-fd 3 --symmetric --cipher-algo AES256 \
        --output "$destino.parcial" 3<<<"$RESPALDO_CLAVE"
    mv "$destino.parcial" "$destino"
    echo "Respaldo en $destino. Filas en la base:"
    pg 'psql -XAt -F " " "$DATABASE_URL"' <<<"$CONTAR"
    ;;
  probar)
    [ -f "${2:-}" ] || falta "el archivo del respaldo"
    temporal="trama-respaldo-$$"
    trap '"$MOTOR" stop -t 1 "$temporal" >/dev/null 2>&1 || true' EXIT
    "$MOTOR" run -d --rm --name "$temporal" --network none -e POSTGRES_HOST_AUTH_METHOD=trust "$PG_IMAGEN" >/dev/null
    # Por TCP: durante la inicialización el servidor solo escucha por socket
    for _ in $(seq 60); do
      "$MOTOR" exec "$temporal" pg_isready -q -h 127.0.0.1 -U postgres && break
      sleep 0.5
    done
    descifrar "$2" | "$MOTOR" exec -i "$temporal" pg_restore --exit-on-error --no-owner -U postgres -d postgres
    echo "Filas en el respaldo:"
    "$MOTOR" exec -i "$temporal" psql -XAt -F " " -U postgres <<<"$CONTAR"
    ;;
  restaurar)
    [ -n "$DATABASE_URL" ] || falta DATABASE_URL
    [ -f "${2:-}" ] || falta "el archivo del respaldo"
    usar_version_del_servidor
    tablas="$(pg 'psql -XAt "$DATABASE_URL"' <<<"SELECT count(*) FROM pg_tables WHERE schemaname = 'public'")"
    [ "$tablas" = 0 ] || { echo "La base de destino ya tiene $tablas tablas; usa una vacía." >&2; exit 1; }
    descifrar "$2" | pg 'pg_restore --exit-on-error --single-transaction --no-owner --dbname="$DATABASE_URL"'
    echo "Restaurado. Filas en la base:"
    pg 'psql -XAt -F " " "$DATABASE_URL"' <<<"$CONTAR"
    ;;
  *)
    sed -n '2,12s/^# \{0,1\}//p' "$0"
    exit 1
    ;;
esac
