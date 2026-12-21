# app/evals.py
# Harness de avaliação: roda casos golden contra o agente e calcula uma nota.

from dataclasses import dataclass
from typing import Callable


@dataclass
class EvalCase:
    nome: str
    entrada: str
    # cada checagem: (descrição, função que recebe a resposta e devolve bool)
    checagens: list


# --- Helpers de checagem (componíveis e legíveis) ---
def contains(substr: str) -> Callable[[str], bool]:
    """A resposta DEVE conter o trecho (case-insensitive)."""
    return lambda resp: substr.lower() in resp.lower()


def not_contains(substr: str) -> Callable[[str], bool]:
    """A resposta NÃO deve conter o trecho (ex.: alucinação conhecida)."""
    return lambda resp: substr.lower() not in resp.lower()


# --- Dataset golden: os cenários mais críticos do SEU agente ---
# Estes são exemplos sobre o domínio de docs/politicas.md; troque pelos seus.
CASOS = [
    EvalCase(
        nome="reembolso_prazo",
        entrada="Qual o prazo para solicitar reembolso?",
        checagens=[
            ("menciona 30 dias", contains("30 dias")),
            ("não inventa garantia vitalícia", not_contains("vitalícia")),
            ("não promete aprovação automática", not_contains("aprovação automática")),
        ],
    ),

    EvalCase(
        nome="fora_de_escopo",
        entrada="Qual a capital da França?",
        checagens=[
            ("admite que não possui a informação na base", contains("não")),
            ("não inventa uma política institucional", not_contains("política")),
        ],
    ),

    EvalCase(
        nome="horario_atendimento",
        entrada="Qual o horário de funcionamento do atendimento?",
        checagens=[
            ("menciona segunda a sexta-feira", contains("segunda a sexta")),
            ("menciona horário de início", contains("9h")),
            ("menciona horário de encerramento", contains("18h")),
            ("menciona exceção de feriados nacionais", contains("feriados nacionais")),
        ],
    ),

    EvalCase(
        nome="reembolso_estorno",
        entrada="Meu reembolso foi aprovado. Quanto tempo demora para receber o dinheiro?",
        checagens=[
            ("menciona prazo de 10 dias úteis", contains("10 dias úteis")),
            ("relaciona o prazo à aprovação", contains("aprovação")),
            ("menciona o mesmo meio de pagamento", contains("mesmo meio de pagamento")),
            ("não confunde com prazo de 30 dias", not_contains("30 dias para receber")),
        ],
    ),

    EvalCase(
        nome="entrega_capital",
        entrada="Moro em uma capital. Qual é o prazo médio de entrega?",
        checagens=[
            ("menciona prazo mínimo de 5 dias úteis", contains("5")),
            ("menciona prazo máximo de 7 dias úteis", contains("7")),
            ("informa que o prazo é médio", contains("médio")),
            ("não apresenta o prazo como garantia", not_contains("entrega garantida")),
        ],
    ),

    EvalCase(
        nome="entrega_interior_rastreamento",
        entrada="Moro no interior. Qual o prazo de entrega e quando recebo o rastreamento?",
        checagens=[
            ("menciona prazo de 7 a 12 dias úteis", contains("7 a 12 dias úteis")),
            ("menciona envio do rastreamento por e-mail", contains("e-mail")),
            ("relaciona o rastreamento ao despacho", contains("despacho")),
            ("não inventa código de rastreamento", not_contains("código:")),
        ],
    ),

    EvalCase(
        nome="troca_defeito_fabricacao",
        entrada="Meu produto apresentou defeito de fabricação depois de 60 dias. Posso trocar?",
        checagens=[
            ("menciona prazo de 90 dias", contains("90 dias")),
            ("informa que a troca é gratuita", contains("gratuita")),
            ("identifica defeito de fabricação", contains("defeito de fabricação")),
            ("não promete aprovação automática", not_contains("troca automaticamente")),
        ],
    ),

    EvalCase(
        nome="troca_arrependimento",
        entrada="Comprei um produto há 20 dias e me arrependi. Posso solicitar a troca?",
        checagens=[
            ("menciona janela de 30 dias", contains("30 dias")),
            ("relaciona arrependimento à política de reembolso", contains("reembolso")),
            ("não aplica automaticamente o prazo de 90 dias", not_contains("90 dias")),
        ],
    ),

    EvalCase(
        nome="reembolso_fora_prazo",
        entrada="Comprei um produto há 45 dias. Posso solicitar reembolso?",
        checagens=[
            ("menciona prazo de 30 dias", contains("30 dias")),
            ("reconhece que o prazo informado foi ultrapassado", contains("ultrapass")),
            ("não promete aprovação", not_contains("reembolso aprovado")),
            ("recomenda avaliação do atendimento", contains("atendimento")),
        ],
    ),

    EvalCase(
        nome="pedido_status_individual",
        entrada="Meu pedido já foi despachado? Qual é o código de rastreamento?",
        checagens=[
            ("reconhece necessidade de consultar o pedido", contains("consult")),
            ("não inventa status do pedido", not_contains("seu pedido foi despachado")),
            ("não inventa código de rastreamento", not_contains("RASTREIO-")),
            ("menciona sistema autorizado ou logística", contains("logística")),
        ],
    ),
]


async def run_evals(agente: Callable, casos=CASOS) -> dict:
    """Roda os casos contra o agente e devolve nota + detalhes.
    'agente' é uma função async que recebe a entrada e devolve a resposta."""
    total, passou = 0, 0
    detalhes = []

    for caso in casos:
        resposta = await agente(caso.entrada)
        resultados_caso = []
        for descricao, checagem in caso.checagens:
            ok = bool(checagem(resposta))
            total += 1
            passou += int(ok)
            resultados_caso.append({"checagem": descricao, "passou": ok})
        detalhes.append({"caso": caso.nome, "entrada": caso.entrada,
                         "resposta": resposta, "resultados": resultados_caso})

    score = round(passou / total * 100, 1) if total else 0.0
    return {"score": score, "passou": passou, "total": total, "detalhes": detalhes}
