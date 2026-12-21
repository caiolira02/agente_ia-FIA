
# app/graph.py
# Grafo conversacional + fluxo Human-in-the-Loop.

from typing import Annotated, Optional
from typing_extensions import TypedDict

from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode, tools_condition
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import interrupt, Command

from app.agent import SYSTEM_PROMPT, build_model


# ============================================================
# ESTADO COMPARTILHADO
# ============================================================

class AgentState(TypedDict):
    messages: Annotated[list, add_messages]

    # Campos do Human-in-the-Loop
    pending_action: Optional[str]
    approved: Optional[bool]


# ============================================================
# CHECKPOINTER
# ============================================================

def build_checkpointer():
    """
    Memória das conversas (Aula 3), guardada no processo.

    Simples de propósito: um restart apaga as conversas, mas os dados
    importantes (casos, consultorias, auditoria, métricas) ficam no Postgres.
    Para memória durável, a evolução é o AsyncPostgresSaver
    (pacote langgraph-checkpoint-postgres, já nas dependências).
    """
    return InMemorySaver()


# Um único checkpointer para os dois grafos.
_checkpointer = build_checkpointer()


# ============================================================
# GRAFO CONVERSACIONAL
# ============================================================

def build_graph(tools):
    """
    Constrói o agente conversacional.
    Deve ser chamado depois do carregamento das ferramentas.
    """

    tool_node = ToolNode(tools)

    def model_node(state: AgentState) -> dict:

        # O modelo é criado a cada chamada: assim, trocar o modelo ou a
        # chave na tela de Configurações vale na hora, sem reiniciar.
        model = build_model(tools)

        messages = [
            {
                "role": "system",
                "content": SYSTEM_PROMPT,
            }
        ] + state["messages"]

        response = model.invoke(messages)

        return {
            "messages": [response]
        }

    builder = StateGraph(AgentState)

    builder.add_node("model", model_node)
    builder.add_node("tools", tool_node)

    builder.add_edge(START, "model")

    builder.add_conditional_edges(
        "model",
        tools_condition,
    )

    builder.add_edge("tools", "model")

    return builder.compile(
        checkpointer=_checkpointer
    )


# ============================================================
# HUMAN-IN-THE-LOOP
# ============================================================

def propor_acao_node(state: AgentState) -> dict:
    """
    Propõe uma ação que depende de aprovação humana.
    """

    acao = "Registrar uma transferência de R$ 500 para a conta destino."

    return {
        "pending_action": acao,
        "messages": [
            {
                "role": "assistant",
                "content": f"Proponho: {acao}",
            }
        ],
    }


def aprovacao_humana_node(state: AgentState) -> dict:
    """
    Interrompe o fluxo e aguarda a decisão humana.
    """

    decisao = interrupt(
        {
            "acao_proposta": state["pending_action"],
            "pergunta": (
                "Você aprova esta ação? "
                "Responda 'aprovar' ou 'rejeitar'."
            ),
        }
    )

    return {
        "approved": decisao == "aprovar"
    }


def executar_acao_node(state: AgentState) -> dict:
    """
    Executa ou cancela a ação conforme a aprovação.
    """

    if state.get("approved"):
        msg = f"Ação executada: {state['pending_action']}"
    else:
        msg = "Ação cancelada pela revisão humana."

    return {
        "messages": [
            {
                "role": "assistant",
                "content": msg,
            }
        ],
        "pending_action": None,
    }


def build_approval_graph():
    """
    Constrói o fluxo:
    propor -> aprovação humana -> executar.
    """

    builder = StateGraph(AgentState)

    builder.add_node("propor", propor_acao_node)
    builder.add_node("aprovacao", aprovacao_humana_node)
    builder.add_node("executar", executar_acao_node)

    builder.add_edge(START, "propor")
    builder.add_edge("propor", "aprovacao")
    builder.add_edge("aprovacao", "executar")
    builder.add_edge("executar", END)

    return builder.compile(
        checkpointer=_checkpointer
    )
