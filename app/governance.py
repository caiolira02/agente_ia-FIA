# app/governance.py
# Camada de governança (Aula 10): guardrails (bordas) + trilha de auditoria.
# Governança básica é disciplina, não ferramenta.

import json
import logging
import re

from app import db


# ============================================================
# GUARDRAIL DE ENTRADA — roda ANTES do modelo
# ============================================================

# Termos que indicam pedido fora de política. Ajuste à sua realidade.
BLOCKLIST = ["senha", "cartão de crédito", "dados pessoais de terceiros"]


def guardrail_entrada(texto: str):
    """Retorna (permitido: bool, motivo: str|None)."""
    baixo = texto.lower()
    for termo in BLOCKLIST:
        if termo in baixo:
            return False, f"pedido bloqueado: contém '{termo}'"
    return True, None


# ============================================================
# GUARDRAIL DE SAÍDA — roda ANTES de responder
# ============================================================

# Remove o que parece um segredo (ex.: chave de API).
_SEGREDO = re.compile(r"sk-[A-Za-z0-9_\-]{8,}")


def guardrail_saida(texto: str) -> str:
    return _SEGREDO.sub("[REDACTED]", texto)


# ============================================================
# TRILHA DE AUDITORIA
# ============================================================

_audit = logging.getLogger("auditoria")
_audit.setLevel(logging.INFO)
if not _audit.handlers:
    _audit.addHandler(logging.StreamHandler())


def audit_log(evento: dict) -> None:
    """Registra um evento estruturado: no console E no Postgres (destino durável)."""
    linha = json.dumps(evento, ensure_ascii=False)
    _audit.info(linha)
    db.execute("INSERT INTO auditoria (evento) VALUES (%s)", (db.Jsonb(evento),))


def ultimos_eventos(limite: int = 50) -> list[dict]:
    linhas = db.query(
        "SELECT ts, evento FROM auditoria ORDER BY id DESC LIMIT %s", (limite,)
    )
    return [{"ts": l["ts"].isoformat(), **l["evento"]} for l in linhas]
