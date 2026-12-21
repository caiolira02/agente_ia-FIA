# app/casos.py
# Casos de uso dos grupos (1, 2 e 3), com histórico de versões no Postgres.
# Os textos iniciais estão em casos/grupo-N.md; a cada "Salvar nova versão"
# no frontend, o grupo evolui o caso sem perder o que veio antes.

import os

from app import db

GRUPOS = [1, 2, 3]


def seed_casos(pasta: str = "casos") -> None:
    """Na primeira subida, grava o texto inicial de cada grupo."""
    for grupo in GRUPOS:
        ja_existe = db.query("SELECT 1 FROM casos WHERE grupo = %s LIMIT 1", (grupo,))
        caminho = os.path.join(pasta, f"grupo-{grupo}.md")
        if not ja_existe and os.path.exists(caminho):
            salvar_versao(grupo, open(caminho, encoding="utf-8").read())


def caso_atual(grupo: int) -> dict:
    """A versão mais recente do caso, com o total de versões."""
    linhas = db.query(
        "SELECT texto, criado_em, (SELECT count(*) FROM casos WHERE grupo = %s) AS versoes "
        "FROM casos WHERE grupo = %s ORDER BY id DESC LIMIT 1",
        (grupo, grupo),
    )
    if not linhas:
        return {"grupo": grupo, "texto": "", "versoes": 0}
    l = linhas[0]
    return {"grupo": grupo, "texto": l["texto"], "versoes": l["versoes"],
            "atualizado_em": l["criado_em"].isoformat()}


def salvar_versao(grupo: int, texto: str) -> None:
    db.execute("INSERT INTO casos (grupo, texto) VALUES (%s, %s)", (grupo, texto))
