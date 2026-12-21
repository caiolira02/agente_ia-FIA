#!/bin/sh
# start.sh — sobe o Postgres interno (se preciso) e depois a API.
set -e

if [ -z "$DATABASE_URL" ]; then
  echo "[start] DATABASE_URL vazio: subindo o PostgreSQL dentro do container"

  PGBIN="/usr/lib/postgresql/$(ls /usr/lib/postgresql)/bin"
  PGDATA="/var/lib/postgresql/data"

  # 1. Cria o banco na primeira vez (usuário 'agente', só acesso local).
  if [ ! -s "$PGDATA/PG_VERSION" ]; then
    mkdir -p "$PGDATA"
    chown postgres:postgres "$PGDATA"
    su postgres -c "$PGBIN/initdb -D $PGDATA -U agente --auth=trust" > /dev/null
  fi

  # 2. Liga o Postgres só em localhost, com pouca memória (cabe no plano free).
  su postgres -c "$PGBIN/pg_ctl -D $PGDATA -l /tmp/postgres.log -w start \
    -o '-c listen_addresses=localhost -c shared_buffers=32MB -c max_connections=20'"

  # 3. Cria o database do projeto, se ainda não existir.
  if ! su postgres -c "$PGBIN/psql -U agente -d postgres -tAc \"SELECT 1 FROM pg_database WHERE datname='agentedb'\"" | grep -q 1; then
    su postgres -c "$PGBIN/createdb -U agente agentedb"
  fi

  export DATABASE_URL="postgresql://agente@localhost:5432/agentedb"
fi

# O Render injeta a porta em $PORT; --host 0.0.0.0 aceita tráfego externo.
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
