# STATUS — Progresso do Projeto (`AI_Job_Hunter`)

**Última atualização:** 2026-12-06  
**Fase atual:** **Implementação v1 concluída (Fases 0 a 6)** — suíte de testes offline verde (`13 passed`), CLI e Dashboard Streamlit prontos para uso.

---

## Resumo por Fase

| Fase | Escopo | Status |
| :--- | :--- | :---: |
| **Fase 0** | Entrevista de alinhamento (`/grill-me`) e documentação base (`PRD`, `SPEC`, `ARCHITECTURE`, `DESIGN`, `AGENTS`, `MEMORY`, `README`, `STATUS`) | Concluída |
| **Fase 1** | Fundação do projeto (`pyproject.toml`, `.gitignore`, `.env.example`, YAMLs de exemplo, modelos Pydantic, `config.py`, `llm.py`, `index_store.py`) | Concluída |
| **Fase 2** | Coleta & Deduplicação (`BaseCollector`, Apify LinkedIn, Apify Indeed, Adzuna API, Dry-Run, Manual, normalizador + deduplicação cruzada + fixtures) | Concluída |
| **Fase 3** | Perfil & Scoring (leitor de PDF/DOCX/MD com cache SHA-256 + motor determinístico de score/dealbreakers) | Concluída |
| **Fase 4** | Agentes CrewAI & Flow (`Job Parser`, `Profile Matcher`, `Career Analyst`, `Application Assistant` + `JobHunterFlow` com salvamento incremental e vaga avulsa) | Concluída |
| **Fase 5** | Renderização & PDF (`summary.md`, `analysis.md`, `application_pack.md`, `tailored_resume.md`, `templates/resume_ats.html` + gerador PDF ATS-friendly via `xhtml2pdf`) | Concluída |
| **Fase 6** | CLI (`Typer + Rich`), Dashboard local Streamlit (3 abas: Ranking/Análises, Executar Busca, Vaga Avulsa) e suíte offline `pytest` (`13 passed`) | Concluída |

---

## Validação Executada

- Ambiente Python `3.12.8` instalado em `.venv` via `uv`.
- `pytest -v`: **13 passed** (normalização/deduplicação cruzada, motor de scoring e dealbreakers, coletores Apify/Adzuna/Dry-Run, persistência atômica `IndexStore`, geração de PDF ATS-friendly extraível via `pypdf` e integração ponta a ponta do `JobHunterFlow` offline).
- CLI `ai-job-hunter --help` validada (`run`, `analyze-text`, `list`, `set-status`, `ui`).
- Importação do Dashboard Streamlit (`ai_job_hunter.dashboard.app`) validada.

---

## Pendências do Usuário (para rodar com dados reais)

- [ ] Copiar `.env.example` para `.env` e preencher suas chaves: `GEMINI_API_KEY` ou `OPENAI_API_KEY`, `APIFY_API_TOKEN`, `ADZUNA_APP_ID` e `ADZUNA_APP_KEY`.
- [ ] Copiar `config/search.yaml.example` -> `config/search.yaml` e ajustar queries/fontes.
- [ ] Copiar `config/profile.yaml.example` -> `config/profile.yaml`, colocar seu currículo em `data/` e ajustar `resume_path`, preferências e *dealbreakers*.
- [ ] Rodar `ai-job-hunter ui` (ou `ai-job-hunter run --dry-run --mock-llm` para testar sem custo).
