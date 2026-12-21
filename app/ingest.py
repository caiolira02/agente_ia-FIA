# app/ingest.py
# Indexação (fase offline do RAG): lê docs/, faz chunking, gera
# embeddings e grava no pgvector.
#
# Pelo frontend: Aula 3 > "Indexar a base".
# Pelo terminal: python -m app.ingest

import glob
import os

from app import rag


def load_documents(folder: str = "docs") -> list[tuple[str, str]]:
    """Lê todos os .txt e .md da pasta docs/ como (fonte, conteúdo)."""
    caminhos = glob.glob(os.path.join(folder, "*.txt")) + glob.glob(os.path.join(folder, "*.md"))
    return [(c, open(c, encoding="utf-8").read()) for c in caminhos]


def main() -> int:
    docs = load_documents()
    if not docs:
        print("Nenhum documento em docs/. Adicione .txt ou .md e rode de novo.")
        return 0
    n = rag.indexar(docs)
    print(f"{len(docs)} documento(s) -> {n} chunk(s) gravados no pgvector.")
    return n


if __name__ == "__main__":
    main()
