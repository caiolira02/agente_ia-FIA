# app/db.py
# Conexão com o PostgreSQL e criação das tabelas do projeto.
# Um único lugar para falar com o banco: fica fácil de ler e de trocar.

import os
import time

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb  # para gravar dicionários em colunas JSONB


def database_url() -> str:
    """URL para o psycopg (formato postgresql://).

    O Render entrega 'postgresql://...'; o .env do curso usava
    'postgresql+psycopg://...' (formato do SQLAlchemy). Aceitamos os dois.
    """
    url = os.getenv("DATABASE_URL", "")
    if not url:
        raise RuntimeError("DATABASE_URL não configurada.")
    return url.replace("postgresql+psycopg://", "postgresql://").replace(
        "postgres://", "postgresql://", 1
    )


def sqlalchemy_url() -> str:
    """URL para o langchain-postgres (PGVector), que usa SQLAlchemy + psycopg 3."""
    return database_url().replace("postgresql://", "postgresql+psycopg://", 1)


def connect():
    """Abre uma conexão. Use com 'with connect() as conn:' (commit automático)."""
    return psycopg.connect(database_url(), row_factory=dict_row, autocommit=True)


def query(sql: str, params=None) -> list[dict]:
    """Executa um SELECT e devolve a lista de linhas (dicionários)."""
    with connect() as conn:
        return conn.execute(sql, params).fetchall()


def execute(sql: str, params=None) -> None:
    """Executa um INSERT/UPDATE/DELETE."""
    with connect() as conn:
        conn.execute(sql, params)


SCHEMA = """
CREATE EXTENSION IF NOT EXISTS vector;

-- Configurações gerais (a chave da OpenAI fica CRIPTOGRAFADA aqui)
CREATE TABLE IF NOT EXISTS configuracoes (
    chave TEXT PRIMARY KEY,
    valor TEXT NOT NULL
);

-- Casos de uso dos grupos, com histórico de versões
CREATE TABLE IF NOT EXISTS casos (
    id SERIAL PRIMARY KEY,
    grupo INT NOT NULL,
    texto TEXT NOT NULL,
    criado_em TIMESTAMPTZ DEFAULT now()
);

-- Cada execução do Agente Consultor
CREATE TABLE IF NOT EXISTS consultorias (
    id SERIAL PRIMARY KEY,
    grupo INT NOT NULL,
    thread_id TEXT NOT NULL,
    pedido TEXT,
    mercado TEXT,
    gtm TEXT,
    relatorio TEXT,
    status TEXT DEFAULT 'aguardando_aprovacao',
    criado_em TIMESTAMPTZ DEFAULT now()
);

-- Métricas de negócio (Aula 6) — agora sobrevivem a um restart
CREATE TABLE IF NOT EXISTS metricas (
    nome TEXT PRIMARY KEY,
    valor INT NOT NULL DEFAULT 0
);

-- Trilha de auditoria (Aula 10)
CREATE TABLE IF NOT EXISTS auditoria (
    id SERIAL PRIMARY KEY,
    ts TIMESTAMPTZ DEFAULT now(),
    evento JSONB NOT NULL
);

-- Histórico das avaliações (Aula 8): medir, melhorar, remedir
CREATE TABLE IF NOT EXISTS avaliacoes (
    id SERIAL PRIMARY KEY,
    rotulo TEXT,
    modelo TEXT,
    score REAL,
    detalhes JSONB,
    criado_em TIMESTAMPTZ DEFAULT now()
);
"""


def init_db(tentativas: int = 10) -> None:
    """Cria a extensão pgvector e as tabelas (idempotente: pode rodar sempre).

    Tenta algumas vezes: no primeiro deploy o banco pode ainda estar subindo.
    """
    for i in range(1, tentativas + 1):
        try:
            with connect() as conn:
                conn.execute(SCHEMA)
            return
        except psycopg.OperationalError as exc:
            if i == tentativas:
                raise RuntimeError(
                    "Não consegui conectar ao PostgreSQL. No Render, confira se o app e o "
                    "banco estão na MESMA região (a URL interna só funciona assim) ou use "
                    "a External Database URL."
                ) from exc
            print(f"[DB] Banco indisponível (tentativa {i}/{tentativas}): {exc}. Nova tentativa em 5 s...")
            time.sleep(5)
