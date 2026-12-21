# app/metrics.py
# Métrica de NEGÓCIO (Aula 6): conta eventos de valor gerados pelo agente.
# Na Aula 6 o contador era em memória; aqui ele vai para o Postgres,
# para sobreviver a um restart (o "em produção" que o guia mencionava).

from app import db


def record_event(name: str, amount: int = 1) -> None:
    """Registra um evento de valor (ex.: 'tarefas_concluidas')."""
    db.execute(
        "INSERT INTO metricas (nome, valor) VALUES (%s, %s) "
        "ON CONFLICT (nome) DO UPDATE SET valor = metricas.valor + EXCLUDED.valor",
        (name, amount),
    )


def get_metrics() -> dict:
    """Devolve um instantâneo das métricas de negócio acumuladas."""
    return {l["nome"]: l["valor"] for l in db.query("SELECT nome, valor FROM metricas ORDER BY nome")}
