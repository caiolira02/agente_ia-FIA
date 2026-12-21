# app/consultor.py
# AGENTE CONSULTOR — o exercício de fechamento do curso.
#
# É o mesmo padrão do time da Aula 7 (supervisor + trabalhadores + estado
# compartilhado), agora com LLM de verdade e juntando o que vimos no curso:
#
#   consultor (supervisor) ──► estudo_mercado   (usa RAG nos docs do grupo — Aula 3)
#            ▲            ──► go_to_market      (lê o estudo de mercado — handoff)
#            │            ──► consolidar        (relatório + canvas da Aula 6)
#            └─────────── ──► revisao_humana    (aprovação humana — Aula 5)

from typing import Annotated, Literal, Optional
from typing_extensions import TypedDict

from langgraph.graph import StateGraph, START
from langgraph.graph.message import add_messages
from langgraph.types import Command, interrupt

from app import config, rag
from app.graph import build_checkpointer


# ============================================================
# ESTADO COMPARTILHADO
# ============================================================

class ConsultorState(TypedDict):
    messages: Annotated[list, add_messages]   # rastro das etapas
    grupo: int
    caso: str            # texto do caso de uso do grupo
    pedido: str          # orientação extra do aluno (opcional)
    mercado: str         # escrito pelo subagente de Estudo de Mercado
    gtm: str             # escrito pelo subagente de Go-to-Market
    relatorio: str       # escrito pelo consultor
    aprovado: Optional[bool]


# ============================================================
# PROMPTS DE CADA PAPEL
# ============================================================

MERCADO_PROMPT = """Você é o subagente de ESTUDO DE MERCADO de uma consultoria de IA.
Analise o caso de uso e entregue, em markdown e em português do Brasil:

1. **Problema e oportunidade** — dimensione com os números do caso (mostre as contas).
2. **Alternativas** — que tipos de solução existem hoje para esse problema
   (não invente nomes de empresas nem números de mercado).
3. **Benchmarks e premissas** — o que é razoável esperar e o que precisa ser comprovado.
   Quando faltar dado, escreva "hipótese a validar".
4. **Lacunas de dados** — o que o grupo precisa levantar.

Seja objetivo: no máximo 350 palavras."""

GTM_PROMPT = """Você é o subagente de GO-TO-MARKET de uma consultoria de IA.
A partir do caso de uso e do estudo de mercado, entregue, em markdown e em português do Brasil:

1. **Patrocinador e usuários** — quem decide, quem usa, quem pode resistir.
2. **Piloto** — escopo, duração e critério de sucesso.
3. **Rollout em fases** — do piloto à operação.
4. **Gestão da mudança** — treinamento e comunicação.
5. **KPIs** — cada um com alvo e prazo.
6. **Riscos e mitigação** — inclua aprovação humana onde o erro custa caro.

Seja objetivo: no máximo 350 palavras."""

CONSULTOR_PROMPT = """Você é o CONSULTOR líder. Consolide o trabalho dos subagentes em um
relatório para um patrocinador cético, em markdown e em português do Brasil:

## Diagnóstico
Duas ou três frases.

## Canvas do business case
Os cinco campos da Aula 6: Caso de uso, Linha de base, Ganhos esperados,
Custos totais (visíveis + ocultos) e KPIs de sucesso.

## Checagem das contas
Refaça economia, custo, ROI e payback com os números do caso, mostrando o cálculo.
Aponte números inconsistentes e campos faltando (ex.: "XXX"). Não invente valores:
se faltar dado, diga qual.

## Recomendação
Seguir, ajustar ou não seguir — e por quê.

## Próximos passos
Três itens concretos.

No máximo 600 palavras."""


def _perguntar(prompt_sistema: str, conteudo: str) -> str:
    """Uma chamada ao modelo escolhido em Configurações."""
    resposta = config.llm(temperature=0.3).invoke(
        [{"role": "system", "content": prompt_sistema},
         {"role": "user", "content": conteudo}]
    )
    return resposta.content


def _contexto(state: ConsultorState) -> str:
    texto = f"# Caso de uso do Grupo {state['grupo']}\n\n{state['caso']}"
    if state.get("pedido"):
        texto += f"\n\n# Orientação do grupo\n{state['pedido']}"
    return texto


# ============================================================
# SUBAGENTES (TRABALHADORES)
# ============================================================

def estudo_mercado_node(state: ConsultorState) -> Command[Literal["consultor"]]:
    """Subagente 1: estudo de mercado. Consulta os documentos do grupo (RAG)."""
    try:
        docs = rag.buscar(state["caso"][:500], k=4, grupo=state["grupo"])
        apoio = "\n\n".join(d.page_content for d in docs)
    except Exception:
        apoio = ""   # sem documentos do grupo: segue só com o caso

    conteudo = _contexto(state)
    if apoio:
        conteudo += f"\n\n# Documentos de apoio do grupo (RAG)\n{apoio}"

    analise = _perguntar(MERCADO_PROMPT, conteudo)
    return Command(
        goto="consultor",
        update={"mercado": analise,
                "messages": [{"role": "assistant", "content": "[estudo_mercado] análise entregue"}]},
    )


def go_to_market_node(state: ConsultorState) -> Command[Literal["consultor"]]:
    """Subagente 2: go-to-market. Lê o estudo de mercado do estado (handoff)."""
    conteudo = _contexto(state) + f"\n\n# Estudo de mercado\n{state['mercado']}"
    plano = _perguntar(GTM_PROMPT, conteudo)
    return Command(
        goto="consultor",
        update={"gtm": plano,
                "messages": [{"role": "assistant", "content": "[go_to_market] plano entregue"}]},
    )


# ============================================================
# CONSULTOR (SUPERVISOR) + CONSOLIDAÇÃO + APROVAÇÃO HUMANA
# ============================================================

def consolidar_node(state: ConsultorState) -> Command[Literal["consultor"]]:
    """O consultor escreve o relatório final a partir dos dois subagentes."""
    conteudo = (
        _contexto(state)
        + f"\n\n# Estudo de mercado\n{state['mercado']}"
        + f"\n\n# Go-to-market\n{state['gtm']}"
    )
    relatorio = _perguntar(CONSULTOR_PROMPT, conteudo)
    return Command(
        goto="consultor",
        update={"relatorio": relatorio,
                "messages": [{"role": "assistant", "content": "[consultor] relatório consolidado"}]},
    )


def revisao_humana_node(state: ConsultorState) -> Command[Literal["consultor"]]:
    """Pausa o grafo até o grupo aprovar ou rejeitar o relatório (Aula 5)."""
    decisao = interrupt({
        "relatorio": state["relatorio"],
        "pergunta": "Vocês aprovam este relatório? Responda 'aprovar' ou 'rejeitar'.",
    })
    return Command(
        goto="consultor",
        update={"aprovado": decisao == "aprovar",
                "messages": [{"role": "assistant", "content": f"[revisao_humana] {decisao}"}]},
    )


def consultor_node(
    state: ConsultorState,
) -> Command[Literal["estudo_mercado", "go_to_market", "consolidar", "revisao_humana", "__end__"]]:
    """Supervisor: decide o próximo passo OLHANDO O QUE JÁ FOI FEITO (como na Aula 7)."""
    if not state.get("mercado"):
        return Command(goto="estudo_mercado")
    if not state.get("gtm"):
        return Command(goto="go_to_market")
    if not state.get("relatorio"):
        return Command(goto="consolidar")
    if state.get("aprovado") is None:
        return Command(goto="revisao_humana")
    return Command(goto="__end__")


def build_consultor_graph():
    builder = StateGraph(ConsultorState)
    builder.add_node("consultor", consultor_node)
    builder.add_node("estudo_mercado", estudo_mercado_node)
    builder.add_node("go_to_market", go_to_market_node)
    builder.add_node("consolidar", consolidar_node)
    builder.add_node("revisao_humana", revisao_humana_node)
    builder.add_edge(START, "consultor")
    return builder.compile(checkpointer=build_checkpointer())


consultor_graph = build_consultor_graph()
