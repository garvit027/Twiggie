#!/usr/bin/env bash
# Optional native alternative to Compose for the generated, local-only .env.
set -euo pipefail
cd "$(dirname "$0")/.."
cluster="$PWD/.local/postgres"

case "${1:-}" in
  stop) exec pg_ctl -D "$cluster" -w stop ;;
  start) ;;
  *) echo "Usage: bash scripts/local_postgres.sh start|stop" >&2; exit 2 ;;
esac

# Read only the generated values, without executing anything in the file.
while IFS='=' read -r key value; do
  case "$key" in
    POSTGRES_HOST|POSTGRES_DB|POSTGRES_USER|POSTGRES_PASSWORD|POSTGRES_PORT)
      if [[ -z "${!key+x}" ]]; then export "$key=$value"; fi ;;
  esac
done < .env
if [[ "$POSTGRES_HOST" != 127.0.0.1 || ! "$POSTGRES_PORT" =~ ^[0-9]{1,5}$ ]]; then
  echo "This helper requires 127.0.0.1 and a numeric port." >&2
  exit 1
fi

for name in "$POSTGRES_DB" "$POSTGRES_USER"; do
  if [[ ! "$name" =~ ^[a-z_][a-z0-9_]*$ ]]; then
    echo "Use simple lowercase database and user names." >&2
    exit 1
  fi
done

# Keep inherited libpq routing settings from redirecting the local checks.
unset PGSERVICE PGSERVICEFILE
export PGHOSTADDR=127.0.0.1
export PGHOST="$POSTGRES_HOST" PGPORT="$POSTGRES_PORT" PGUSER="$POSTGRES_USER"
export PGPASSWORD="${POSTGRES_PASSWORD:?Set a local password in .env}"
if [[ ! -f "$cluster/PG_VERSION" ]]; then
  mkdir -p -m 700 "$PWD/.local"
  initdb -D "$cluster" -U "$PGUSER" --auth=scram-sha-256 --encoding=UTF8 \
    --pwfile=<(printf '%s\n' "$PGPASSWORD")
fi
if ! pg_ctl -D "$cluster" status >/dev/null; then
  pg_ctl -D "$cluster" -l "$PWD/.local/postgres.log" -w \
    -o "-h 127.0.0.1 -p $PGPORT -c unix_socket_directories=''" start
fi
# A changed port must never direct database creation to an unrelated instance.
if [[ "$(psql -XAt -d postgres -c 'SHOW data_directory')" != "$cluster" ]]; then
  echo "The configured port does not point to this project's PostgreSQL cluster." >&2
  exit 1
fi
databases=$(psql -XAt -d postgres -c 'SELECT datname FROM pg_database')
if ! grep -Fxq -- "$POSTGRES_DB" <<< "$databases"; then
  createdb -- "$POSTGRES_DB"
fi
psql -X -d "$POSTGRES_DB" -c 'SELECT 1 AS ready'
