# app/agent.py
# Ferramentas locais, RAG, Skills e modelo de linguagem.

from langchain.tools import tool

from app import config, rag
from app.skills_loader import descobrir_skills, resumo_para_prompt
from app.tools_externas import lookup_cep


# ============================================================
# FERRAMENTA 1 - CALCULADORA (Aula 1)
# ============================================================

@tool
def calculator(expression: str) -> str:
    """
    Avalia uma expressão aritmética simples.
    Exemplo: '3 * (4 + 2)'.
    Use para cálculos exatos em vez de estimar.
    """
    try:
        return str(eval(expression, {"__builtins__": {}}, {}))
    except Exception as exc:
        return f"Erro ao calcular: {exc}"


# ============================================================
# FERRAMENTA 2 - RAG / KNOWLEDGE SEARCH (Aulas 2 e 3)
# ============================================================

@tool
def knowledge_search(query: str) -> str:
    """
    Busca informações sobre políticas e conhecimento do domínio
    na base de conhecimento da empresa. Use para perguntas sobre
    regras, procedimentos ou informações institucionais.
    """
    docs = rag.buscar(query, k=4)
    if not docs:
        return "Nada encontrado na base de conhecimento."
    return "\n\n".join(f"[{d.metadata.get('source')}]\n{d.page_content}" for d in docs)


# ============================================================
# SYSTEM PROMPT
# ============================================================

SYSTEM_PROMPT = (
    "Você é um assistente objetivo, confiável e responde em português brasileiro. "
    "Use 'calculator' para cálculos exatos, "
    "'knowledge_search' para perguntas sobre políticas e informações "
    "da empresa, e 'lookup_cep' para consultar endereços a partir de um CEP. "
    "Responda com base nos resultados das ferramentas. "
    "Se a busca de conhecimento não encontrar a informação, diga que não sabe. "
    "Se uma ferramenta falhar, explique e responda de forma concisa. "
    "Se a informação NÃO estiver na base, diga claramente que NÃO TEM "
    "essa informação. Nunca invente."
)


# ============================================================
# SKILLS (Aula 9)
# ============================================================

SKILLS = descobrir_skills("skills")

SYSTEM_PROMPT += "\n\n" + resumo_para_prompt(SKILLS)


# ============================================================
# FERRAMENTAS LOCAIS + MCP
# ============================================================

def build_tools(mcp_tools=None):
    """
    Combina ferramentas desenvolvidas localmente
    com ferramentas disponibilizadas por servidores MCP.
    """
    tools = [calculator, knowledge_search, lookup_cep]
    if mcp_tools:
        tools.extend(mcp_tools)
    return tools


# ============================================================
# MODELO
# ============================================================

def build_model(tools):
    """Cria o modelo escolhido em Configurações e vincula as ferramentas."""
    return config.llm().bind_tools(tools)
