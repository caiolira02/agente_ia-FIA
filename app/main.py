# app/main.py
# API FastAPI + frontend.
#
# Rotas das aulas (as mesmas que vocês já conhecem):
#   /chat    Aulas 1-4, 9 e 10 — agente conversacional governado
#   /action  Aula 5 — dispara uma ação que precisa de aprovação
#   /resume  Aula 5 — aprova ou rejeita
#   /metrics Aula 6 — métricas de negócio
#   /team    Aula 7 — time multiagente
#   /evals   Aula 8 — harness de avaliação
#
# Rotas novas, usadas pelo frontend:
#   /api/config      Configurações (chave da OpenAI, modelo, embedding)
#   /api/consultor   Agente Consultor (Estudo de Mercado + Go-to-Market)
#   /api/...         apoio às telas (grafos, skills, auditoria, casos...)

import hmac
import os
import uuid
from contextlib import asynccontextmanager

from dotenv import load_dotenv

load_dotenv()  # lê o .env quando você roda com uvicorn direto (sem docker compose)

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.types import Command
from pydantic import BaseModel

from app import casos, config, db, rag
from app.carga import preparar_banco
from app.agent import SKILLS, build_tools
from app.consultor import consultor_graph
from app.evals import run_evals
from app.governance import audit_log, guardrail_entrada, guardrail_saida, ultimos_eventos
from app.graph import build_approval_graph, build_graph
from app.ingest import load_documents
from app.judge import judge
from app.mas import team_graph
from app.mcp_client import carregar_tools_mcp
from app.metrics import get_metrics, record_event
from app.skills_loader import carregar_skill


# ============================================================
# LANGFUSE (opcional) — só liga se as chaves estiverem no ambiente
# ============================================================

def _callbacks() -> list:
    if not os.getenv("LANGFUSE_PUBLIC_KEY"):
        return []
    from langfuse.langchain import CallbackHandler
    return [CallbackHandler()]


def _config(thread_id: str) -> dict:
    return {"configurable": {"thread_id": thread_id}, "callbacks": _callbacks()}


def exigir_chave() -> None:
    """Bloqueia as rotas que usam o modelo enquanto a chave não foi configurada."""
    if not config.get_api_key():
        raise HTTPException(400, "Configure a chave da OpenAI na tela Configurações.")


# ============================================================
# LIFESPAN — INICIALIZAÇÃO
# ============================================================

@asynccontextmanager
async def lifespan(app: FastAPI):
    print("[API] Inicializando aplicação...")

    # 1. Banco: confere tabelas, casos dos grupos e base do RAG e recarrega
    #    o que estiver faltando (o Postgres interno pode recomeçar vazio).
    app.state.carga = preparar_banco()

    # 2. Ferramentas: locais + MCP (Aula 9).
    mcp_tools = await carregar_tools_mcp()
    app.state.tools = build_tools(mcp_tools)
    print(f"[AGENT] Total de ferramentas: {len(app.state.tools)}")

    # 3. Grafos. O modelo é lido das Configurações a cada chamada,
    #    então os grafos sobem mesmo sem a chave configurada.
    app.state.graph = build_graph(app.state.tools)
    app.state.approval_graph = build_approval_graph()

    print("[API] Aplicação pronta.")
    yield


app = FastAPI(title="Agentes de IA — FIA", lifespan=lifespan)


# ============================================================
# MODELOS DE REQUISIÇÃO
# ============================================================

class ChatRequest(BaseModel):
    message: str
    thread_id: str = "default"


class ActionRequest(BaseModel):
    message: str
    thread_id: str = "default"


class ResumeRequest(BaseModel):
    decision: str
    thread_id: str = "default"


class TeamRequest(BaseModel):
    tarefa: str
    thread_id: str = "default"


class ConfigRequest(BaseModel):
    api_key: str | None = None
    modelo: str | None = None
    embedding_modelo: str | None = None


class DocumentoRequest(BaseModel):
    nome: str
    conteudo: str
    grupo: int | None = None


class JudgeRequest(BaseModel):
    pergunta: str
    resposta: str
    criterio: str


class CasoRequest(BaseModel):
    texto: str


class ConsultorRequest(BaseModel):
    grupo: int
    pedido: str = ""


class ConsultorResumeRequest(BaseModel):
    thread_id: str
    decision: str


# ============================================================
# FRONTEND + HEALTH
# ============================================================

app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/", include_in_schema=False)
def index():
    return FileResponse("static/index.html")


@app.get("/health")
def health():
    return {"status": "ok"}


# ============================================================
# CONFIGURAÇÕES
# ============================================================

@app.get("/api/config")
def ler_config():
    return config.resumo_publico()


@app.get("/api/banco")
def estado_banco(request: Request):
    """O que a última verificação do banco encontrou/recarregou."""
    return request.app.state.carga


@app.post("/api/banco/recarregar")
def recarregar_banco(request: Request):
    request.app.state.carga = preparar_banco()
    audit_log({"acao": "recarregar_banco", **request.app.state.carga})
    return request.app.state.carga


@app.get("/api/config/modelos")
def modelos_mini():
    try:
        return {"modelos": config.listar_modelos_mini()}
    except Exception:
        return {"modelos": config.MODELOS_MINI_RESERVA}


@app.post("/api/config")
def salvar_config(req: ConfigRequest, request: Request, x_admin_pin: str = Header(default="")):
    # Se o professor definiu ADMIN_PIN no ambiente, só quem tem o PIN altera.
    pin = os.getenv("ADMIN_PIN")
    if pin and not hmac.compare_digest(pin, x_admin_pin):
        raise HTTPException(403, "PIN do professor inválido.")

    chave_nova = (req.api_key or "").strip() or None
    if chave_nova:
        try:
            config.testar_chave(chave_nova)
        except Exception:
            raise HTTPException(400, "A OpenAI recusou esta chave. Confira e tente de novo.")

    config.salvar(chave_nova, req.modelo, req.embedding_modelo)
    audit_log({"acao": "config", "modelo": config.get_modelo(),
               "embedding": config.get_embedding_modelo(), "chave_trocada": bool(chave_nova)})

    # Com chave ou embedding novos, confere o banco de novo: a base do RAG
    # é indexada se estiver faltando (ex.: coleção nova do embedding).
    resultado = config.resumo_publico()
    if chave_nova or req.embedding_modelo:
        try:
            request.app.state.carga = preparar_banco()
            resultado["banco"] = request.app.state.carga
        except Exception as exc:
            resultado["aviso"] = f"Configuração salva, mas a carga do banco falhou: {exc}"
    return resultado


# ============================================================
# CHAT GOVERNADO (Aulas 1-4, 9 e 10)
# ============================================================

def passos_da_rodada(messages: list) -> list[str]:
    """O que o agente fez nesta pergunta: chamadas de ferramenta e retornos."""
    ultimo_humano = max(i for i, m in enumerate(messages) if isinstance(m, HumanMessage))
    passos = []
    for m in messages[ultimo_humano + 1:]:
        if isinstance(m, AIMessage) and m.tool_calls:
            for chamada in m.tool_calls:
                passos.append(f"🔧 {chamada['name']}({chamada['args']})")
        elif isinstance(m, ToolMessage):
            passos.append(f"↩ {m.name}: {str(m.content)[:300]}")
    return passos


@app.post("/chat")
async def chat(req: ChatRequest, request: Request):
    exigir_chave()

    # 1) Guardrail de ENTRADA — barra o proibido antes de gastar uma chamada.
    permitido, motivo = guardrail_entrada(req.message)
    if not permitido:
        audit_log({"thread_id": req.thread_id, "acao": "chat", "permitido": False, "motivo": motivo})
        return {"status": "bloqueado", "answer": "Não posso ajudar com esse pedido.", "passos": []}

    # 2) O agente age.
    state = {"messages": [{"role": "user", "content": req.message}],
             "pending_action": None, "approved": None}
    result = await request.app.state.graph.ainvoke(state, config=_config(req.thread_id))

    # 3) Guardrail de SAÍDA — sanitiza antes de devolver.
    resposta = guardrail_saida(result["messages"][-1].content)

    # 4) Métrica de negócio + auditoria.
    record_event("tarefas_concluidas")
    audit_log({"thread_id": req.thread_id, "acao": "chat", "permitido": True})
    return {"status": "concluido", "answer": resposta, "passos": passos_da_rodada(result["messages"])}


# ============================================================
# APOIO ÀS TELAS: grafos, ferramentas, skills, documentos
# ============================================================

@app.get("/api/grafo/{nome}")
def grafo(nome: str, request: Request):
    """Desenho Mermaid do grafo (Aula 2: entender o grafo antes de escrevê-lo)."""
    grafos = {
        "agente": request.app.state.graph,
        "aprovacao": request.app.state.approval_graph,
        "time": team_graph,
        "consultor": consultor_graph,
    }
    if nome not in grafos:
        raise HTTPException(404, "Grafo não encontrado.")
    return {"mermaid": grafos[nome].get_graph().draw_mermaid()}


@app.get("/api/tools")
def ferramentas(request: Request):
    return [{"nome": t.name, "descricao": t.description} for t in request.app.state.tools]


@app.get("/api/skills")
def skills():
    return [{"nome": nome, "descricao": s["description"], "instrucoes": carregar_skill(SKILLS, nome)}
            for nome, s in SKILLS.items()]


@app.post("/api/ingest")
def ingest():
    """Aula 3: indexa a pasta docs/ no pgvector."""
    exigir_chave()
    docs = load_documents()
    return {"documentos": len(docs), "chunks": rag.indexar(docs)}


@app.post("/api/documentos")
def adicionar_documento(req: DocumentoRequest):
    """Indexa um texto enviado pela tela (opcionalmente marcado com o grupo)."""
    exigir_chave()
    chunks = rag.indexar([(req.nome, req.conteudo)], grupo=req.grupo)
    audit_log({"acao": "documento", "nome": req.nome, "grupo": req.grupo, "chunks": chunks})
    return {"chunks": chunks}


# ============================================================
# HUMAN-IN-THE-LOOP (Aula 5)
# ============================================================

@app.post("/action")
def action(req: ActionRequest, request: Request):
    """Dispara o fluxo de aprovação humana: o grafo pausa e espera a decisão."""
    state = {"messages": [{"role": "user", "content": req.message}],
             "pending_action": None, "approved": None}
    graph = request.app.state.approval_graph
    graph.invoke(state, config=_config(req.thread_id))

    snapshot = graph.get_state(_config(req.thread_id))
    if snapshot.interrupts:
        payload = snapshot.interrupts[0].value
        return {"status": "aguardando_aprovacao",
                "acao_proposta": payload.get("acao_proposta"),
                "pergunta": payload.get("pergunta")}
    return {"status": "concluido"}


@app.post("/resume")
def resume(req: ResumeRequest, request: Request):
    """Retoma somente uma execução que esteja aguardando aprovação."""
    decisao = req.decision.strip().lower()
    if decisao not in ("aprovar", "rejeitar"):
        raise HTTPException(400, "Decisão inválida. Use 'aprovar' ou 'rejeitar'.")

    config_ = _config(req.thread_id)
    graph = request.app.state.approval_graph
    if not graph.get_state(config_).interrupts:
        raise HTTPException(409, f"Nenhuma aprovação pendente para a thread '{req.thread_id}'.")

    result = graph.invoke(Command(resume=decisao), config=config_)
    if decisao == "aprovar":
        record_event("acoes_aprovadas")
    else:
        record_event("acoes_rejeitadas")
    audit_log({"thread_id": req.thread_id, "acao": "aprovacao", "decisao": decisao})
    return {"status": "concluido", "answer": result["messages"][-1].content}


# ============================================================
# MÉTRICAS DE NEGÓCIO (Aula 6)
# ============================================================

@app.get("/metrics")
def metrics():
    return {"business_metrics": get_metrics()}


# ============================================================
# TIME MULTIAGENTE (Aula 7)
# ============================================================

@app.post("/team")
def team(req: TeamRequest):
    state = {"messages": [{"role": "user", "content": req.tarefa}],
             "tarefa": req.tarefa, "pesquisa": "", "resposta": "",
             "pesquisa_feita": False, "redacao_feita": False}
    result = team_graph.invoke(state, config=_config(req.thread_id))
    return {"resposta": result["resposta"], "etapas": [m.content for m in result["messages"]]}


# ============================================================
# AVALIAÇÃO (Aula 8)
# ============================================================

@app.get("/evals")
async def evals(request: Request, rotulo: str = "sem rótulo"):
    """Roda os casos golden e guarda a nota para comparar antes × depois."""
    exigir_chave()
    graph = request.app.state.graph

    async def agente(entrada: str) -> str:
        # thread_id único por caso: cada avaliação é uma conversa isolada.
        state = {"messages": [{"role": "user", "content": entrada}],
                 "pending_action": None, "approved": None}
        result = await graph.ainvoke(state, config=_config(f"eval-{uuid.uuid4()}"))
        return result["messages"][-1].content

    resultado = await run_evals(agente)
    db.execute(
        "INSERT INTO avaliacoes (rotulo, modelo, score, detalhes) VALUES (%s, %s, %s, %s)",
        (rotulo, config.get_modelo(), resultado["score"], db.Jsonb(resultado)),
    )
    return resultado


@app.get("/api/avaliacoes")
def historico_avaliacoes():
    linhas = db.query(
        "SELECT id, rotulo, modelo, score, criado_em FROM avaliacoes ORDER BY id DESC LIMIT 20"
    )
    return [{**l, "criado_em": l["criado_em"].isoformat()} for l in linhas]


@app.post("/api/judge")
def avaliar_com_juiz(req: JudgeRequest):
    exigir_chave()
    return judge(req.pergunta, req.resposta, req.criterio)


# ============================================================
# AUDITORIA (Aula 10)
# ============================================================

@app.get("/api/auditoria")
def auditoria():
    return ultimos_eventos()


# ============================================================
# AGENTE CONSULTOR — Estudo de Mercado + Go-to-Market
# ============================================================

def _grupo_valido(grupo: int) -> None:
    if grupo not in casos.GRUPOS:
        raise HTTPException(404, "Escolha o grupo 1, 2 ou 3.")


@app.get("/api/casos/{grupo}")
def ler_caso(grupo: int):
    _grupo_valido(grupo)
    return casos.caso_atual(grupo)


@app.post("/api/casos/{grupo}")
def salvar_caso(grupo: int, req: CasoRequest):
    _grupo_valido(grupo)
    casos.salvar_versao(grupo, req.texto)
    audit_log({"acao": "caso_atualizado", "grupo": grupo})
    return casos.caso_atual(grupo)


@app.post("/api/consultor")
def consultor(req: ConsultorRequest):
    """Roda o time até o relatório e PAUSA para a aprovação do grupo."""
    exigir_chave()
    _grupo_valido(req.grupo)

    permitido, motivo = guardrail_entrada(req.pedido)
    if not permitido:
        audit_log({"acao": "consultor", "grupo": req.grupo, "permitido": False, "motivo": motivo})
        raise HTTPException(400, "Não posso ajudar com esse pedido.")

    thread_id = f"consultor-{req.grupo}-{uuid.uuid4().hex[:8]}"
    state = {"messages": [{"role": "user", "content": req.pedido or "Analisar o caso"}],
             "grupo": req.grupo, "caso": casos.caso_atual(req.grupo)["texto"],
             "pedido": req.pedido, "mercado": "", "gtm": "", "relatorio": "", "aprovado": None}
    result = consultor_graph.invoke(state, config=_config(thread_id))

    mercado = guardrail_saida(result["mercado"])
    gtm = guardrail_saida(result["gtm"])
    relatorio = guardrail_saida(result["relatorio"])
    db.execute(
        "INSERT INTO consultorias (grupo, thread_id, pedido, mercado, gtm, relatorio) "
        "VALUES (%s, %s, %s, %s, %s, %s)",
        (req.grupo, thread_id, req.pedido, mercado, gtm, relatorio),
    )
    record_event("consultorias_geradas")
    audit_log({"acao": "consultor", "grupo": req.grupo, "thread_id": thread_id, "permitido": True})

    return {"status": "aguardando_aprovacao", "thread_id": thread_id,
            "etapas": [m.content for m in result["messages"]],
            "mercado": mercado, "gtm": gtm, "relatorio": relatorio}


@app.post("/api/consultor/resume")
def consultor_resume(req: ConsultorResumeRequest):
    decisao = req.decision.strip().lower()
    if decisao not in ("aprovar", "rejeitar"):
        raise HTTPException(400, "Decisão inválida. Use 'aprovar' ou 'rejeitar'.")

    config_ = _config(req.thread_id)
    if not consultor_graph.get_state(config_).interrupts:
        raise HTTPException(409, "Nada aguardando aprovação (o servidor pode ter reiniciado). Rode de novo.")

    consultor_graph.invoke(Command(resume=decisao), config=config_)
    status = "aprovado" if decisao == "aprovar" else "rejeitado"
    db.execute("UPDATE consultorias SET status = %s WHERE thread_id = %s", (status, req.thread_id))
    record_event("consultorias_aprovadas" if status == "aprovado" else "consultorias_rejeitadas")
    audit_log({"acao": "consultor_revisao", "thread_id": req.thread_id, "decisao": decisao})
    return {"status": status}


@app.get("/api/consultorias/{grupo}")
def consultorias(grupo: int):
    _grupo_valido(grupo)
    linhas = db.query(
        "SELECT id, thread_id, pedido, status, relatorio, criado_em FROM consultorias "
        "WHERE grupo = %s ORDER BY id DESC LIMIT 10",
        (grupo,),
    )
    return [{**l, "criado_em": l["criado_em"].isoformat()} for l in linhas]
