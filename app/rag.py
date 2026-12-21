# app/rag.py
# RAG com PostgreSQL + pgvector: vector store, indexação e busca.

import hashlib

from langchain_core.documents import Document
from langchain_postgres import PGVector
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app import config, db


def nome_colecao() -> str:
    """Uma coleção por modelo de embedding.

    Vetores de modelos diferentes têm tamanhos diferentes e não podem
    ser comparados. Trocar o modelo na tela = começar uma coleção nova.
    """
    return "conhecimento_" + config.get_embedding_modelo().replace("-", "_")


def get_vector_store() -> PGVector:
    return PGVector(
        embeddings=config.embeddings(),
        collection_name=nome_colecao(),
        connection=db.sqlalchemy_url(),
        use_jsonb=True,
    )


def total_indexado() -> int:
    """Quantos chunks existem na coleção atual (0 se ela ainda não existe)."""
    tabela = db.query("SELECT to_regclass('langchain_pg_embedding') AS t")[0]["t"]
    if not tabela:
        return 0
    return db.query(
        "SELECT count(*) AS n FROM langchain_pg_embedding e "
        "JOIN langchain_pg_collection c ON c.uuid = e.collection_id WHERE c.name = %s",
        (nome_colecao(),),
    )[0]["n"]


def indexar(textos: list[tuple[str, str]], grupo: int | None = None) -> int:
    """Quebra os textos em chunks, gera embeddings e grava no pgvector.

    textos: lista de (nome_da_fonte, conteúdo).
    grupo: se informado, marca os chunks como do grupo (filtro do Consultor).
    Devolve o número de chunks gravados.
    """
    splitter = RecursiveCharacterTextSplitter(chunk_size=800, chunk_overlap=120)
    chunks, ids = [], []

    for fonte, conteudo in textos:
        metadata = {"source": fonte}
        if grupo is not None:
            metadata["grupo"] = str(grupo)
        partes = splitter.split_documents([Document(page_content=conteudo, metadata=metadata)])
        for i, parte in enumerate(partes):
            chunks.append(parte)
            # id estável: reindexar o mesmo arquivo ATUALIZA em vez de duplicar
            ids.append(hashlib.md5(f"{grupo}:{fonte}:{i}".encode()).hexdigest())

    if chunks:
        get_vector_store().add_documents(chunks, ids=ids)
    return len(chunks)


def buscar(pergunta: str, k: int = 4, grupo: int | None = None) -> list[Document]:
    """Busca por similaridade. Com 'grupo', procura só nos documentos dele."""
    filtro = {"grupo": str(grupo)} if grupo is not None else None
    return get_vector_store().similarity_search(pergunta, k=k, filter=filtro)
