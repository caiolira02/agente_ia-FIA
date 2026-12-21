# app/carga.py
# Verifica o que falta no PostgreSQL e recarrega.
#
# Roda a cada subida do app. Com o Postgres dentro do container (plano free
# do Render), o banco pode recomeçar vazio a qualquer restart; com o docker
# compose ele normalmente já está completo e nada é refeito.
# Cada passo é idempotente: rodar de novo não duplica nada.

from app import casos, config, db, rag
from app.ingest import load_documents


def preparar_banco() -> dict:
    """Confere cada peça do banco e recarrega só o que estiver faltando."""
    estado = {}

    # 1. Extensão pgvector + tabelas do projeto.
    db.init_db()
    estado["tabelas"] = "ok"

    # 2. Casos de uso dos grupos (texto inicial de casos/grupo-N.md).
    faltando = [g for g in casos.GRUPOS if casos.caso_atual(g)["versoes"] == 0]
    casos.seed_casos()
    estado["casos"] = f"recarregados grupos {faltando}" if faltando else "ok"

    # 3. Base de conhecimento do RAG (docs/ no pgvector).
    #    Gerar embeddings exige a chave; sem ela, fica para quando for salva.
    if not config.get_api_key():
        estado["base_rag"] = "aguardando a chave da OpenAI"
    elif rag.total_indexado() > 0:
        estado["base_rag"] = f"ok ({rag.total_indexado()} chunks)"
    else:
        try:
            estado["base_rag"] = f"recarregada ({rag.indexar(load_documents())} chunks)"
        except Exception as exc:   # ex.: chave inválida — o app sobe mesmo assim
            estado["base_rag"] = f"falhou: {exc}"

    print(f"[CARGA] {estado}")
    return estado
