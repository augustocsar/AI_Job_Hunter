# AI_Job_Hunter

Assistente pessoal de busca, qualificação e preparação de candidaturas para vagas de emprego, alimentado por **CrewAI Flows**, **Apify** (LinkedIn + Indeed), **API oficial do Adzuna**, **CLI** e **Dashboard local em Streamlit**.

## O que o projeto faz

1. **Coleta multi-fonte plugável:** busca vagas usando **Actors públicos do Apify** (LinkedIn e Indeed, sem login/cookies) e a **API oficial do Adzuna**, cada fonte configurável individualmente via YAML — além de modo `--dry-run` e análise de **vaga avulsa** (colando a descrição).
2. **Normalização & Deduplicação cruzada:** converte todas as fontes para um schema JSON único e elimina duplicatas entre fontes e entre execuções anteriores.
3. **Extração inteligente (`Job Parser`):** identifica requisitos obrigatórios/desejáveis, tecnologias, senioridade, modalidade, salário e idioma da vaga.
4. **Match com rubrica estruturada (`Profile Matcher` + Motor de Score):** compara a vaga ao seu currículo (PDF/DOCX/MD) e às preferências/regras rígidas (*dealbreakers*), gerando uma nota transparente de `0–100`.
5. **Análise de carreira em PT-BR (`Career Analyst`):** destaca pontos fortes, gaps, riscos, dicas de mitigação e recomendação clara (candidatar ou não).
6. **Pacote completo de candidatura (`Application Assistant`):** para vagas recomendadas acima do corte (padrão `>= 70`), gera no **idioma da vaga**:
   - Ajustes concretos no currículo (bullets + palavras-chave ATS);
   - Carta de apresentação direcionada;
   - Mensagem curta para recrutador no LinkedIn;
   - **Currículo completo adaptado em Markdown e PDF** (1 coluna, 100% ATS-friendly, sem inventar experiências).

## Stack Principal

- **Linguagem:** Python 3.11+
- **Orquestração multi-agente:** CrewAI + CrewAI Flows (via LiteLLM — Gemini / OpenAI configuráveis via `.env`)
- **Coleta:** Apify Client (Actors públicos) + `httpx` (Adzuna API)
- **Validação de dados:** Pydantic v2
- **Persistência:** Arquivos locais (`data/jobs_index.json` + pastas `outputs/YYYY-MM-DD/`)
- **Geração de PDF:** Jinja2 + template HTML/CSS ATS-friendly -> PDF
- **Interfaces:** CLI (`Typer` + `Rich`) e Dashboard local (`Streamlit`)

## Documentação do Projeto

| Documento | Finalidade |
| :--- | :--- |
| [PRD.md](./PRD.md) | Requisitos de produto, escopo v1, personas, fluxos e critérios de sucesso |
| [SPEC.md](./SPEC.md) | Especificação técnica consolidada, schemas, configurações e fases |
| [ARCHITECTURE.md](./ARCHITECTURE.md) | Arquitetura de módulos, diagramas de fluxo, resiliência e ADRs |
| [DESIGN.md](./DESIGN.md) | Design do Dashboard Streamlit, CLI, relatórios Markdown e template PDF ATS |
| [AGENTS.md](./AGENTS.md) | Guia para agentes de desenvolvimento + especificação dos 5 agentes CrewAI |
| [MEMORY.md](./MEMORY.md) | Decisões registradas, premissas, restrições e aprendizados do projeto |
| [STATUS.md](./STATUS.md) | Estado atual, checklist por fase e próximos passos |

## Instalação e Uso (Windows / PowerShell)

```powershell
# 1. Criar ambiente virtual e instalar o pacote (com uv)
uv venv --python 3.12 .venv
uv pip install --python .venv\Scripts\python.exe -e ".[dev]"

# 2. Copiar arquivos de configuração (nunca commite .env, search.yaml ou profile.yaml)
Copy-Item .env.example .env
Copy-Item config\search.yaml.example config\search.yaml
Copy-Item config\profile.yaml.example config\profile.yaml

# 3. Testar a pipeline ponta a ponta sem gastar créditos de coleta nem tokens de LLM
.venv\Scripts\ai-job-hunter.exe run --dry-run --mock-llm --resume .\seu_curriculo.pdf

# 4. Executar busca real sob demanda (com suas chaves no .env)
.venv\Scripts\ai-job-hunter.exe run --limit 15

# 5. Analisar uma vaga avulsa
.venv\Scripts\ai-job-hunter.exe analyze-text --title "AI Engineer" --company "Acme" --file vaga.txt

# 6. Abrir o Dashboard local em Streamlit
.venv\Scripts\ai-job-hunter.exe ui

# 7. Rodar a suíte de testes unitários e de integração offline
.venv\Scripts\pytest.exe -v
```

> **Status atual:** Implementação v1 concluída e validada (`13 passed` no `pytest`). Veja [STATUS.md](./STATUS.md) para detalhes.
