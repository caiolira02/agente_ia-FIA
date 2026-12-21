# app/config.py
# Configurações gerais, editadas pela tela "Configurações" do frontend.
#
# Regras:
# - A chave da OpenAI é gravada CRIPTOGRAFADA no banco (Fernet + APP_SECRET).
# - Depois de gravada, ela nunca volta para o navegador: só mostramos o final.
# - Todo o projeto pede o modelo por aqui (llm() e embeddings()),
#   então trocar o modelo na tela vale para o agente inteiro.

import base64
import hashlib
import os

from cryptography.fernet import Fernet
from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from openai import OpenAI

from app import db

MODELO_PADRAO = "gpt-4o-mini"
EMBEDDING_PADRAO = "text-embedding-3-small"
EMBEDDINGS_DISPONIVEIS = ["text-embedding-3-small", "text-embedding-3-large"]

# Lista de reserva, usada quando ainda não há chave para consultar a OpenAI.
MODELOS_MINI_RESERVA = ["gpt-4o-mini", "gpt-4.1-mini", "gpt-5-mini", "o4-mini"]


# ============================================================
# CRIPTOGRAFIA DA CHAVE
# ============================================================

def _fernet() -> Fernet:
    """Deriva uma chave Fernet a partir do segredo APP_SECRET do ambiente."""
    segredo = os.getenv("APP_SECRET")
    if not segredo:
        raise RuntimeError("APP_SECRET não configurado no ambiente.")
    chave = base64.urlsafe_b64encode(hashlib.sha256(segredo.encode()).digest())
    return Fernet(chave)


def _ler(chave: str) -> str | None:
    linhas = db.query("SELECT valor FROM configuracoes WHERE chave = %s", (chave,))
    return linhas[0]["valor"] if linhas else None


def _gravar(chave: str, valor: str) -> None:
    db.execute(
        "INSERT INTO configuracoes (chave, valor) VALUES (%s, %s) "
        "ON CONFLICT (chave) DO UPDATE SET valor = EXCLUDED.valor",
        (chave, valor),
    )


# ============================================================
# LEITURA E GRAVAÇÃO
# ============================================================

def get_api_key() -> str | None:
    """Chave da OpenAI: primeiro a do banco; se não houver, a do ambiente."""
    cifrada = _ler("openai_api_key")
    if cifrada:
        return _fernet().decrypt(cifrada.encode()).decode()
    return os.getenv("OPENAI_API_KEY") or None


def get_modelo() -> str:
    return _ler("modelo") or os.getenv("OPENAI_MODEL") or MODELO_PADRAO


def get_embedding_modelo() -> str:
    return _ler("embedding_modelo") or EMBEDDING_PADRAO


def salvar(api_key: str | None, modelo: str | None, embedding_modelo: str | None) -> None:
    """Grava o que foi informado. Campo vazio = manter o valor atual."""
    if api_key:
        _gravar("openai_api_key", _fernet().encrypt(api_key.encode()).decode())
    if modelo:
        _gravar("modelo", modelo)
    if embedding_modelo:
        _gravar("embedding_modelo", embedding_modelo)


def resumo_publico() -> dict:
    """O que a tela pode ver. A chave aparece só como '…últimos 4'."""
    chave = get_api_key()
    return {
        "api_key_configurada": bool(chave),
        "api_key_final": f"…{chave[-4:]}" if chave else None,
        "modelo": get_modelo(),
        "embedding_modelo": get_embedding_modelo(),
        "embeddings_disponiveis": EMBEDDINGS_DISPONIVEIS,
        "langfuse_ativo": bool(os.getenv("LANGFUSE_PUBLIC_KEY")),
        "pin_exigido": bool(os.getenv("ADMIN_PIN")),
    }


# ============================================================
# MODELOS
# ============================================================

def listar_modelos_mini(api_key: str | None = None) -> list[str]:
    """Pergunta à OpenAI quais modelos 'mini' de chat a chave enxerga."""
    chave = api_key or get_api_key()
    if not chave:
        return MODELOS_MINI_RESERVA
    ignorar = ("audio", "realtime", "transcribe", "tts", "search", "image")
    ids = [m.id for m in OpenAI(api_key=chave).models.list()]
    minis = [i for i in ids if "mini" in i and not any(x in i for x in ignorar)]
    return sorted(minis) or MODELOS_MINI_RESERVA


def testar_chave(api_key: str) -> None:
    """Levanta exceção se a chave for inválida (antes de gravar)."""
    OpenAI(api_key=api_key).models.list()


def llm(temperature: float = 0) -> ChatOpenAI:
    """O modelo de chat escolhido na tela de Configurações.

    Modelos de raciocínio (o1, o3, o4-mini, gpt-5...) não aceitam
    'temperature' diferente do padrão; por isso só enviamos para os demais.
    """
    modelo = get_modelo()
    extras = {}
    if not modelo.startswith(("o1", "o3", "o4", "gpt-5")):
        extras["temperature"] = temperature
    return ChatOpenAI(model=modelo, api_key=get_api_key(), **extras)


def embeddings() -> OpenAIEmbeddings:
    """O modelo de embeddings escolhido na tela de Configurações."""
    return OpenAIEmbeddings(model=get_embedding_modelo(), api_key=get_api_key())
