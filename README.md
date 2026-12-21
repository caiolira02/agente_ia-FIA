# Agentes de IA — Projeto do Curso (FIA)

> **AGENTES DE IA: A revolução da IA** · Aula final
> Um único sistema com tudo o que construímos nas 10 aulas, com frontend nas cores da FIA,
> e um **Agente Consultor** (com os subagentes **Estudo de Mercado** e **Go-to-Market**)
> para cada grupo evoluir o seu caso de uso.

---

## Stack

| Camada | Tecnologia |
|---|---|
| Orquestração | LangGraph (>= 1.0) |
| Componentes / agente | LangChain (>= 1.0) |
| Modelo (LLM) | OpenAI, família *mini*, escolhido na tela de Configurações |
| RAG | PostgreSQL + pgvector + embeddings da OpenAI |
| API + frontend | FastAPI + HTML/CSS/JS puro (sem framework) |
| Integração | MCP (Model Context Protocol) + Skills (SKILL.md) |
| Observabilidade | Langfuse (opcional) |
| Empacotamento | Docker + docker compose (local) |
| Deploy | Render, via Blueprint (`render.yaml`) |

---

## Estrutura

```
agente_ia-FIA/
├── app/
│   ├── main.py           # API FastAPI + rotas do frontend
│   ├── config.py         # Configurações: chave (criptografada), modelo, embedding
│   ├── db.py             # conexão com o Postgres e criação das tabelas
│   ├── agent.py          # ferramentas (calculator, knowledge_search, lookup_cep) + modelo  (Aulas 1-4)
│   ├── graph.py          # grafo do agente + grafo de aprovação humana                    (Aulas 2, 3, 5)
│   ├── rag.py            # pgvector: indexar e buscar                                      (Aula 3)
│   ├── ingest.py         # indexa a pasta docs/                                            (Aula 3)
│   ├── tools_externas.py # ferramenta que chama a API ViaCEP                               (Aula 4)
│   ├── metrics.py        # métrica de negócio, gravada no Postgres                         (Aula 6)
│   ├── mas.py            # time: supervisor + pesquisador + redator                        (Aula 7)
│   ├── evals.py          # casos golden + nota                                             (Aula 8)
│   ├── judge.py          # LLM-as-judge                                                    (Aula 8)
│   ├── mcp_server.py     # servidor MCP com consultar_estoque                              (Aula 9)
│   ├── mcp_client.py     # cliente MCP                                                     (Aula 9)
│   ├── skills_loader.py  # Skills com progressive disclosure                               (Aula 9)
│   ├── governance.py     # guardrails + trilha de auditoria                                (Aula 10)
│   ├── casos.py          # casos de uso dos grupos, com versões
│   └── consultor.py      # AGENTE CONSULTOR (fechamento)
├── static/               # frontend: index.html, style.css, app.js (+ vendor/ com as libs)
├── casos/                # texto inicial dos casos dos grupos 1, 2 e 3
├── docs/                 # base de conhecimento do RAG
├── skills/               # Skills (SKILL.md)
├── docker-compose.yml    # sistema completo local: app + Postgres/pgvector
├── render.yaml           # sistema completo no Render: app + Postgres
├── Dockerfile
└── requirements.txt
```

---

## Rodar na sua máquina (docker compose)

```bash
docker compose up --build
```

Abra **http://localhost:8000**. O compose sobe o PostgreSQL com pgvector e o app;
as tabelas e a extensão `vector` são criadas sozinhas na primeira subida.

Primeiro uso:

1. Abra **⚙ Configurações**, cole a chave da OpenAI e escolha um modelo *mini*.
   Ao salvar, a base de `docs/` já é indexada no pgvector.
2. Percorra a trilha das aulas.
3. Abra o **Agente Consultor**, escolha o seu grupo e rode a consultoria.

Para parar: `docker compose down` (os dados ficam no volume `dados_pg`;
`docker compose down -v` apaga tudo).

> O `.env` é **opcional** (veja `.env.example`): serve para Langfuse, `ADMIN_PIN`
> ou para rodar com `uvicorn` direto, sem compose.

---

## Publicar no Render (sistema completo, com Postgres)

O Render **não lê** `docker-compose.yml`. Quem faz esse papel lá é o `render.yaml`
(Blueprint), que cria o banco e o app de uma vez:

1. Suba o repositório para o GitHub (o `.env` **não** vai junto).
2. No Render: **New +** → **Blueprint** → escolha o repositório.
3. Revise os dois recursos (`agentes-fia-db` e `agentes-fia`) e confirme.
   - `DATABASE_URL` é ligado ao banco automaticamente.
   - `APP_SECRET` é gerado automaticamente.
   - `ADMIN_PIN` e as chaves do Langfuse são opcionais (deixe em branco se não usar).
4. Aguarde o build, abra a URL `.onrender.com` e configure a chave na tela **Configurações**.

> **Tier free:** o app hiberna após ~15 min sem uso (a primeira chamada demora ~1 min),
> e o **Postgres free expira 30 dias após a criação**. Para manter depois disso, mude o
> plano do banco no painel.

---

## Configurações e segurança da chave

- A chave da OpenAI é gravada **criptografada** no Postgres (Fernet, derivada do `APP_SECRET`).
- Depois de gravada, **nunca volta** para o navegador: a tela mostra só os 4 últimos caracteres.
- Antes de gravar, a chave é testada na OpenAI.
- A lista de modelos vem da sua conta (filtrando os *mini*).
- Com `ADMIN_PIN` definido no ambiente, só quem tem o PIN altera as configurações.
  Útil quando a turma inteira usa a mesma URL.
- Trocar o modelo de embedding cria uma coleção nova no pgvector e reindexa a base.
  Vetores de modelos diferentes não se misturam.
- Se trocar o `APP_SECRET`, salve a chave de novo.

---

## O mapa das aulas no sistema

| Aula | Na tela | Rota | Arquivo |
|---|---|---|---|
| 1 | Chat com calculadora + passos | `POST /chat` | `agent.py` |
| 2 | Chat + desenho do grafo | `POST /chat`, `GET /api/grafo/agente` | `graph.py` |
| 3 | Indexar base, enviar documento, memória por thread | `POST /api/ingest`, `/api/documentos` | `rag.py`, `ingest.py` |
| 4 | CEP: caminho feliz e falhas | `POST /chat` | `tools_externas.py` |
| 5 | Disparar ação, aprovar/rejeitar | `POST /action`, `/resume` | `graph.py` |
| 6 | 4 critérios, canvas, métricas | `GET /metrics` | `metrics.py` |
| 7 | Time e handoffs | `POST /team` | `mas.py` |
| 8 | Nota, histórico, LLM-as-judge | `GET /evals`, `/api/avaliacoes`, `/api/judge` | `evals.py`, `judge.py` |
| 9 | Ferramentas MCP + Skills | `POST /chat`, `/api/tools`, `/api/skills` | `mcp_*.py`, `skills_loader.py` |
| 10 | Guardrails + auditoria | `POST /chat`, `/api/auditoria` | `governance.py` |

A documentação interativa da API fica em **/docs**.

---

## O Agente Consultor

É o **mesmo padrão do time da Aula 7** (supervisor + trabalhadores + estado
compartilhado), agora com LLM de verdade e juntando o curso inteiro:

```
consultor (supervisor) ──► estudo_mercado   usa RAG nos documentos do grupo (Aula 3)
        ▲             ──► go_to_market     lê o estudo de mercado: handoff pelo estado (Aula 7)
        │             ──► consolidar       relatório com o canvas do business case (Aula 6)
        └──────────── ──► revisao_humana   o grupo aprova ou rejeita (Aula 5)
```

Além disso: guardrails no pedido e no relatório (Aula 10), métricas
`consultorias_geradas/aprovadas/rejeitadas` (Aula 6) e trilha de auditoria.

Na tela, o grupo:

1. escolhe **Grupo 1, 2 ou 3** na combobox;
2. edita o caso e **salva uma nova versão** (o histórico fica no banco);
3. pode enviar **documentos de apoio** do grupo, que só o Estudo de Mercado do grupo enxerga;
4. roda a consultoria, lê as três abas (Relatório, Estudo de Mercado e Go-to-Market) e **aprova ou rejeita**.

### Exercícios sugeridos

- Peça ao consultor para **refazer as contas** do seu caso (economia, ROI, payback) e confira.
- Escreva 3 casos golden para o Consultor em `evals.py` (Aula 8).
- Dê ao Estudo de Mercado uma ferramenta de verdade (Aula 4) ou via MCP (Aula 9).

---

## Notas de projeto

- **Memória das conversas** fica no processo (`InMemorySaver`): um restart apaga as conversas.
  Casos, consultorias, auditoria, métricas e avaliações ficam no Postgres.
  A evolução natural é o `AsyncPostgresSaver` (pacote já nas dependências).
- As bibliotecas do frontend (marked, DOMPurify, mermaid) estão em `static/vendor/`, sem CDN:
  funciona em rede corporativa.
