# Imagem única: app Python + PostgreSQL com pgvector.
#
# - Sem DATABASE_URL (Render): o start.sh sobe o Postgres DENTRO do container.
# - Com DATABASE_URL (docker compose): usa o banco externo e o Postgres interno fica parado.
FROM python:3.12-slim

# PostgreSQL + pgvector, instalados pelos pacotes da distribuição.
# create_main_cluster=false: nós mesmos criamos o banco no start.sh.
RUN mkdir -p /etc/postgresql-common \
 && echo "create_main_cluster = false" > /etc/postgresql-common/createcluster.conf \
 && apt-get update \
 && apt-get install -y --no-install-recommends postgresql \
 && apt-get install -y --no-install-recommends "postgresql-$(ls /usr/lib/postgresql)-pgvector" \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Dependências primeiro (aproveita o cache de build)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Código, frontend e os dados que o agente lê em tempo de execução
COPY app ./app
COPY static ./static
COPY docs ./docs
COPY skills ./skills
COPY casos ./casos
COPY start.sh .

CMD ["sh", "start.sh"]
