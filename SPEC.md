# AI_Job_Hunter — Especificação Técnica e de Produto (v1)

## 1. Visão Geral

O **AI_Job_Hunter** é um assistente pessoal de busca, qualificação e preparação de candidaturas para vagas de emprego, construído em Python com **CrewAI Flows**, **Apify** (LinkedIn + Indeed), **Adzuna API**, **CLI** e **Dashboard local em Streamlit**.

### Objetivos Principais
1. Coletar vagas de múltiplas fontes configuráveis individualmente (**Apify LinkedIn**, **Apify Indeed**, **Adzuna API**, além de modo `--dry-run` e entrada manual de vaga avulsa).
2. Normalizar todas as vagas para um único schema JSON e aplicar **deduplicação cruzada** (entre fontes e entre execuções anteriores).
3. Extrair requisitos técnicos, senioridade, modalidade, salário, idioma e stack de cada vaga.
4. Comparar cada vaga contra o currículo real do candidato e suas preferências/regras rígidas (*dealbreakers*), calculando um **score de compatibilidade (0–100)** transparente e reproduzível.
5. Gerar uma análise personalizada em **PT-BR** (pontos fortes, requisitos faltantes, riscos e recomendação de candidatura).
6. Para vagas recomendadas acima do score mínimo (padrão `>= 70`), gerar automaticamente no **idioma da vaga**:
   - Ajustes concretos no currículo (bullets reescritos + palavras-chave ATS);
   - Carta de apresentação direcionada;
   - Mensagem curta para recrutador no LinkedIn;
   - **Currículo completo adaptado** em **Markdown** e **PDF** (template HTML/CSS editável, 1 coluna, 100% ATS-friendly).

---

## 2. Arquitetura & Orquestração

O sistema adota uma **arquitetura híbrida com CrewAI Flows**, separando responsabilidades determinísticas (código Python) de raciocínio/redação (agentes LLM) para controlar custos, evitar estouro de contexto e garantir consistência nos dados.

```mermaid
flowchart TD
    A["Config YAML + Currículo (PDF/DOCX/MD)"] --> B["Extrator & Cache de Perfil (hash SHA-256)"]
    C["Fontes Plugáveis\n(Apify LinkedIn | Apify Indeed | Adzuna | Dry-Run | Manual)"] --> D["Normalizador -> RawJob JSON"]
    D --> E["Deduplicação Cruzada\n(lote atual + data/jobs_index.json)"]
    B --> F["CrewAI Flow (por vaga, salvamento incremental)"]
    E --> F

    subgraph Flow["Pipeline por Vaga"]
        F1["Agent: Job Parser\n(LLM_FAST -> ParsedJob)"]
        F2["Validador de Dealbreakers\n(Python determinístico)"]
        F3["Agent: Profile Matcher\n(LLM_SMART -> MatchDimensionScores)"]
        F4["Motor de Score Ponderado\n(Python -> 0..100)"]
        F5["Agent: Career Analyst\n(LLM_SMART -> CareerAnalysis em PT-BR)"]
        F6{"Score >= min_score\nE recomendada?"}
        F7["Agent: Application Assistant\n(LLM_SMART -> Pack + TailoredResume no idioma da vaga)"]
        F8["Renderizador HTML/CSS -> PDF ATS-Friendly"]

        F1 --> F2 --> F3 --> F4 --> F5 --> F6
        F6 -- Sim --> F7 --> F8
        F6 -- Não --> F9["Salva análise & índice JSON"]
        F8 --> F9
    end

    F --> F1
    F9 --> G["outputs/YYYY-MM-DD/ + summary.md"]
    G --> H["CLI & Dashboard Streamlit"]
```

### Divisão de Responsabilidades
| Camada | Tipo | Papel |
| :--- | :--- | :--- |
| **Job Collector** | Python (Flow Step / coletores plugáveis) | Consulta Apify (Actors públicos) e Adzuna API, normaliza para `RawJob`, aplica limites e deduplica. |
| **Job Parser** | Agente CrewAI (`LLM_FAST`) | Extrai requisitos obrigatórios/desejáveis, stack, senioridade, modalidade, salário e idioma da vaga. |
| **Profile Matcher** | Agente CrewAI (`LLM_SMART`) | Avalia aderência por dimensão da rubrica contra o perfil do candidato com evidências concretas. |
| **Score Engine** | Python determinístico | Calcula média ponderada (0–100) pelos pesos do YAML e aplica penalidades/descarte de *dealbreakers*. |
| **Career Analyst** | Agente CrewAI (`LLM_SMART`) | Produz análise crítica em PT-BR: pontos fortes, gaps, riscos, recomendação e justificativa. |
| **Application Assistant** | Agente CrewAI (`LLM_SMART`) | Acionado apenas se `score >= min_score` e `should_apply == True`. Gera ajustes ATS, cover letter, mensagem LinkedIn e currículo completo adaptado no idioma da vaga. |
| **PDF Renderer** | Python (Jinja2 + HTML/CSS -> PDF) | Converte `TailoredResume` no template ATS-friendly (1 coluna) para `.md` e `.pdf`. |

---

## 3. Estrutura de Diretórios

```text
AI_Job_Hunter/
├── SPEC.md
├── pyproject.toml
├── .env.example
├── .gitignore
├── config/
│   ├── search.yaml.example          # Fontes, filtros, limites, Actor IDs
│   └── profile.yaml.example         # Preferências, pesos da rubrica, dealbreakers, caminho do CV
├── templates/
│   └── resume_ats.html              # Template HTML/CSS editável (1 coluna, ATS-friendly)
├── fixtures/
│   └── sample_jobs.json             # Vagas mockadas para --dry-run e testes
├── data/                            # Gerado em runtime (ignorado no git)
│   ├── jobs_index.json              # Índice de deduplicação, metadados e status das vagas
│   └── resume_cache.json            # Cache do perfil estruturado por SHA-256 do currículo
├── outputs/                         # Gerado em runtime (ignorado no git)
│   └── YYYY-MM-DD/
│       ├── summary.md               # Ranking consolidado da execução
│       └── <slug_empresa>_<slug_cargo>_<short_id>/
│           ├── raw_job.json
│           ├── parsed_job.json
│           ├── evaluation.json      # Score + Match + CareerAnalysis
│           ├── analysis.md          # Relatório legível em PT-BR
│           ├── application_pack.md  # Ajustes ATS, cover letter, msg LinkedIn (se recomendada)
│           ├── tailored_resume.md   # Currículo adaptado em Markdown (se recomendada)
│           └── tailored_resume.pdf  # Currículo adaptado em PDF ATS-friendly (se recomendada)
├── src/
│   └── ai_job_hunter/
│       ├── __init__.py
│       ├── config.py                # Carregamento e validação Pydantic de YAML + .env
│       ├── llm.py                   # Fábrica de LLMs via LiteLLM (LLM_FAST / LLM_SMART)
│       ├── models/
│       │   ├── job.py               # RawJob, ParsedJob
│       │   ├── profile.py           # CandidateProfile, SearchConfig, ScoringConfig
│       │   ├── evaluation.py        # MatchDimensionScores, MatchResult, CareerAnalysis
│       │   └── application.py       # ApplicationPackage, TailoredResume
│       ├── collectors/
│       │   ├── base.py              # Interface BaseCollector
│       │   ├── apify_linkedin.py    # Coletor Apify LinkedIn (Actor público configurável)
│       │   ├── apify_indeed.py      # Coletor Apify Indeed (Actor público configurável)
│       │   ├── adzuna.py            # Coletor API oficial Adzuna
│       │   ├── dry_run.py           # Coletor local a partir de fixtures/sample_jobs.json
│       │   └── normalizer.py        # Normalização + deduplicação cruzada
│       ├── profile/
│       │   ├── loader.py            # Leitura de PDF (pypdf), DOCX (python-docx), MD/TXT
│       │   └── extractor.py         # Extração estruturada + cache por SHA-256
│       ├── crew/
│       │   ├── agents.py            # Definição dos agentes CrewAI
│       │   ├── tasks.py             # Definição das tasks com output_pydantic
│       │   └── flow.py              # CrewAI Flow (orquestração por vaga + corte de score)
│       ├── scoring/
│       │   └── engine.py            # Cálculo ponderado + regras de dealbreakers
│       ├── rendering/
│       │   ├── markdown_writer.py   # Geração de summary.md, analysis.md, application_pack.md
│       │   └── pdf_generator.py     # Jinja2 + HTML/CSS -> PDF ATS-friendly
│       ├── storage/
│       │   └── index_store.py       # Leitura/escrita atômica em data/jobs_index.json
│       ├── cli.py                   # CLI (Typer + Rich)
│       └── dashboard/
│           └── app.py               # Interface web local em Streamlit
└── tests/
    ├── test_normalizer_dedup.py
    ├── test_scoring_engine.py
    ├── test_collectors.py
    ├── test_index_store.py
    └── test_pdf_generator.py
```

---

## 4. Fontes de Coleta & Deduplicação Cruzada

Todas as fontes implementam `BaseCollector.collect(config) -> list[RawJob]` e podem ser ativadas ou desativadas individualmente em `config/search.yaml`.

### Fontes Suportadas na v1
1. **Apify — LinkedIn Jobs (`apify_linkedin`):**
   - Usa Actor público (sem login/cookies do LinkedIn para evitar risco de bloqueio de conta).
   - `actor_id` configurável no YAML (com padrão testado para scraping público de vagas LinkedIn).
   - Suporta filtros de keywords, localização, modalidade (remoto/híbrido/presencial), recência e `max_items`.
2. **Apify — Indeed (`apify_indeed`):**
   - Usa Actor público do Apify com `actor_id` configurável no YAML.
   - Suporta keywords, país/localização, recência e `max_items`.
3. **Adzuna — API Oficial (`adzuna`):**
   - Integração REST direta via `httpx` usando `ADZUNA_APP_ID` e `ADZUNA_APP_KEY` do `.env`.
   - Suporta país (ex.: `br`, `us`, `gb`), `what` (termos), `where`, `max_days_old`, `results_per_page` e filtro de salário mínimo.
4. **Modo `--dry-run` (`dry_run`):**
   - Lê vagas de `fixtures/sample_jobs.json`, permitindo validar toda a pipeline sem consumir créditos do Apify ou cota do Adzuna.
5. **Entrada Manual (Vaga Avulsa):**
   - Permite colar título, empresa, URL (opcional) e descrição da vaga diretamente no Streamlit ou via CLI (`ai-job-hunter analyze-text`), criando um `RawJob(source="manual")` que entra direto na pipeline de análise.

### Schema Unificado (`RawJob`)
```python
class RawJob(BaseModel):
    job_id: str                  # Hash determinístico único
    dedup_key: str               # Chave normalizada: empresa + titulo + localizacao
    source: Literal["apify_linkedin", "apify_indeed", "adzuna", "dry_run", "manual"]
    source_id: str | None = None
    title: str
    company: str
    location: str | None = None
    work_mode: str | None = None # remote | hybrid | onsite | unknown
    salary_raw: str | None = None
    description: str
    url: str | None = None
    canonical_url: str | None = None
    posted_at: str | None = None
    collected_at: str            # ISO-8601 UTC
    raw_metadata: dict = Field(default_factory=dict)
```

### Estratégia de Deduplicação Cruzada
A deduplicação ocorre em dois níveis antes de acionar qualquer LLM:
1. **URL canônica:** remoção de query params de rastreamento (`utm_*`, `refId`, `trackingId`, `trk`, etc.) e normalização de host/barra final.
2. **Assinatura semântica (`dedup_key`):** normalização Unicode/lowercase sem acentos e remoção de sufixos societários (`ltda`, `inc`, `s.a.`) sobre `(company, title, normalized_location_or_remote)`.
- Se duas fontes (ex.: LinkedIn e Adzuna) retornarem a mesma vaga na mesma rodada, mantém-se a versão com **descrição mais completa**, registrando ambas as fontes em `raw_metadata["merged_sources"]`.
- Se a vaga já existir em `data/jobs_index.json` (a menos que `--force` seja passado), ela é pulada sem custo de LLM.

---

## 5. Entrada de Perfil, Preferências & Configuração

### Currículo do Candidato
- Formatos aceitos: `.pdf`, `.docx`, `.md`, `.txt`.
- O texto extraído tem seu **SHA-256** calculado; se o hash já estiver em `data/resume_cache.json`, reutiliza-se o `CandidateProfile` estruturado sem chamar o LLM novamente.

### Arquivos de Configuração

#### `.env.example`
```env
# LLMs (LiteLLM format: ex. gemini/gemini-2.5-flash, openai/gpt-4o-mini, etc.)
LLM_FAST=gemini/gemini-2.5-flash
LLM_SMART=gemini/gemini-2.5-pro
GEMINI_API_KEY=
OPENAI_API_KEY=

# Fontes de Coleta
APIFY_API_TOKEN=
ADZUNA_APP_ID=
ADZUNA_APP_KEY=
```

#### `config/search.yaml.example`
```yaml
defaults:
  max_jobs_per_source: 15
  posted_within_days: 7

sources:
  apify_linkedin:
    enabled: true
    actor_id: "curious_coder/linkedin-jobs-scraper" # Configurável
    queries:
      - keywords: "AI Engineer OR Python Developer"
        location: "Brazil"
        remote_only: true
    max_items: 15

  apify_indeed:
    enabled: true
    actor_id: "misceres/indeed-scraper" # Configurável
    queries:
      - keywords: "Python AI Engineer"
        country: "BR"
        location: "Remote"
    max_items: 15

  adzuna:
    enabled: true
    country: "br"
    queries:
      - what: "python ai engineer"
        where: ""
    max_days_old: 7
    max_items: 15
```

#### `config/profile.yaml.example`
```yaml
resume_path: "data/meu_curriculo.pdf"

preferences:
  target_roles:
    - "AI Engineer"
    - "Backend Python Engineer"
  allowed_work_modes: ["remote", "hybrid"]
  min_salary_monthly_brl: null
  languages:
    pt: "native"
    en: "advanced"
  excluded_keywords:
    - "estágio"
    - "intern"
    - "presencial obrigatório"

scoring:
  min_score_to_apply: 70
  weights:
    technical_stack: 0.40
    seniority_experience: 0.25
    domain_responsibilities: 0.20
    language_culture_mode: 0.15
  dealbreaker_policy: "penalize_and_block" # penalize_and_block | skip_before_llm
  dealbreaker_penalty: 35
```

---

## 6. Agentes CrewAI & Contratos de Saída (Pydantic)

Todos os agentes usam `output_pydantic` para eliminar parsing frágil de texto livre.

### Agent 1 — Job Collector (Flow Step determinístico)
- Executa coletores habilitados, normaliza para `RawJob` e realiza deduplicação cruzada.

### Agent 2 — Job Parser (`LLM_FAST`)
- **Entrada:** `RawJob`
- **Saída (`ParsedJob`):**
  - `detected_language`: código ISO (`pt`, `en`, `es`, etc.)
  - `seniority`: `intern | junior | mid | senior | staff | lead | unknown`
  - `work_mode`: `remote | hybrid | onsite | unknown`
  - `salary_min`, `salary_max`, `salary_currency` (quando informados)
  - `required_skills`: `list[str]`
  - `nice_to_have_skills`: `list[str]`
  - `technologies`: `list[str]`
  - `key_responsibilities`: `list[str]`
  - `language_requirements`: `list[str]`
  - `summary_pt`: resumo objetivo da vaga em PT-BR (2–3 frases)

### Agent 3 — Profile Matcher (`LLM_SMART`)
- **Entrada:** `CandidateProfile` + `ParsedJob` + `preferences`
- **Saída (`MatchDimensionScores`):**
  - `technical_stack_score` (`0–100`) + justificativa curta
  - `seniority_experience_score` (`0–100`) + justificativa curta
  - `domain_responsibilities_score` (`0–100`) + justificativa curta
  - `language_culture_mode_score` (`0–100`) + justificativa curta
  - `matched_skills`: `list[str]`
  - `missing_required_skills`: `list[str]`
  - `missing_nice_to_have_skills`: `list[str]`

### Motor de Scoring Determinístico (Python)
- Calcula `raw_score = sum(dim_score * weight)`.
- Avalia *dealbreakers* configurados em `profile.yaml` (ex.: `work_mode == "onsite"` quando só `remote`/`hybrid` são permitidos, ou ocorrência de `excluded_keywords` no título/requisitos).
- Se houver *dealbreaker* violado:
  - Aplica `dealbreaker_penalty` (com piso 0) e registra `dealbreaker_flags`.
  - Marca `blocked_by_dealbreaker = True` (impede disparo automático do `Application Assistant`).
- Opcionalmente (`dealbreaker_policy: "skip_before_llm"`), vagas que violam filtros objetivos após o Parser podem ser encerradas antes do Matcher/Analyst para economizar tokens.

### Agent 4 — Career Analyst (`LLM_SMART`)
- **Idioma obrigatório:** **Português (PT-BR)**.
- **Entrada:** `CandidateProfile`, `ParsedJob`, `MatchResult` (score final + sub-scores + flags).
- **Saída (`CareerAnalysis`):**
  - `recommendation`: `strong_apply | apply | consider | skip`
  - `should_apply`: `bool`
  - `executive_summary`: visão geral direta (3–4 linhas)
  - `strengths`: `list[str]` (pontos fortes do candidato para esta vaga)
  - `gaps_and_risks`: `list[str]` (requisitos faltantes e riscos reais)
  - `mitigation_tips`: `list[str]` (como contornar gaps na entrevista/currículo)
  - `verdict_rationale`: por que vale (ou não) investir tempo nesta candidatura

### Agent 5 — Application Assistant (`LLM_SMART`)
- **Condição de disparo:** `final_score >= scoring.min_score_to_apply` **AND** `career_analysis.should_apply == True` **AND** `not blocked_by_dealbreaker` (ou acionamento manual pelo botão "Gerar Pacote Mesmo Assim" no Streamlit).
- **Idioma obrigatório:** **idioma da vaga** (`ParsedJob.detected_language`), mantendo os rótulos/notas de orientação claros.
- **Regra estrita anti-alucinação:**
  > *Nunca inventar empresas, cargos, datas, métricas, certificações ou tecnologias inexistentes no `CandidateProfile`. Apenas reorganizar, priorizar, destacar evidências reais e adaptar a terminologia para aderência ATS.*
- **Saída (`ApplicationPackage`):**
  - `output_language`: código ISO usado
  - `ats_keywords_to_highlight`: `list[str]`
  - `resume_adjustments`: lista de sugestões concretas (`section`, `original_focus`, `suggested_rewrite`, `reason`)
  - `cover_letter`: carta de apresentação completa e personalizada
  - `linkedin_recruiter_message`: mensagem curta (<= 500 caracteres) pronta para envio
  - `tailored_resume`: objeto estruturado `TailoredResume` (headline, resumo profissional, skills agrupadas, experiências com bullets reescritos, projetos, formação, idiomas)

---

## 7. Geração de Artefatos & PDF ATS-Friendly

### Artefatos por Execução
- `outputs/YYYY-MM-DD/summary.md`: tabela ranqueada por score (maior -> menor), fonte, modalidade, recomendação, gaps principais e link para a pasta da vaga.
- Por vaga (`outputs/YYYY-MM-DD/<empresa>_<cargo>_<id8>/`):
  - `raw_job.json`, `parsed_job.json`, `evaluation.json`
  - `analysis.md` (em PT-BR)
  - Quando recomendada: `application_pack.md`, `tailored_resume.md`, `tailored_resume.pdf`

### PDF ATS-Friendly (Windows-ready)
- Renderizado via **Jinja2** usando `templates/resume_ats.html` (layout 1 coluna, fonte sans-serif padrão, margens limpas, sem tabelas aninhadas, sem ícones/imagens que quebram parsers ATS).
- Engine de PDF em Python puro compatível com Windows sem dependências nativas complexas (ex.: `xhtml2pdf`, evitando problemas de bibliotecas GTK do WeasyPrint no Windows).

---

## 8. Persistência Local & Índice JSON

- Arquivo `data/jobs_index.json` com escrita atômica (escreve em `.tmp` e faz `os.replace`) após cada vaga processada (**salvamento incremental**: uma falha de rede na vaga 10 nunca perde as 9 anteriores).
- Cada entrada no índice guarda:
  - `job_id`, `dedup_key`, `canonical_url`, `source`, `merged_sources`
  - `title`, `company`, `location`, `work_mode`, `detected_language`
  - `final_score`, `recommendation`, `should_apply`, `dealbreaker_flags`
  - `status`: `nova | salva | aplicada | entrevista | descartada`
  - `run_date`, `output_dir`, `has_application_pack`, `pdf_path`
  - `created_at`, `updated_at`

---

## 9. Interfaces (CLI + Dashboard Streamlit)

### CLI (`ai-job-hunter`)
Construída com **Typer + Rich**:
- `ai-job-hunter run` — executa coleta das fontes habilitadas e processa vagas novas.
  - Flags: `--dry-run`, `--source apify_linkedin --source adzuna`, `--limit 10`, `--min-score 75`, `--force`
- `ai-job-hunter analyze-text --title "..." --company "..." --file vaga.txt` — analisa uma vaga avulsa.
- `ai-job-hunter list --min-score 70 --status nova` — lista vagas do índice no terminal.
- `ai-job-hunter ui` — sobe o Dashboard local em Streamlit.

### Dashboard Local em Streamlit (`src/ai_job_hunter/dashboard/app.py`)
1. **Aba "Executar Busca":**
   - Selecionar fontes ativas (Apify LinkedIn, Apify Indeed, Adzuna, Dry-Run), ajustar limite por fonte e score mínimo, e acompanhar logs/progresso em tempo real.
2. **Aba "Vaga Avulsa":**
   - Formulário para colar título, empresa, URL (opcional) e descrição da vaga e rodar a pipeline instantaneamente.
3. **Aba "Ranking & Análises":**
   - Filtros por score mínimo, fonte, modalidade, recomendação e status.
   - Tabela interativa + painel de detalhes exibindo:
     - Sub-scores da rubrica e flags de *dealbreakers*;
     - Análise do `Career Analyst` em PT-BR;
     - Pacote do `Application Assistant` (ajustes ATS, cover letter, mensagem LinkedIn);
     - Botão de download direto do `tailored_resume.pdf` e `tailored_resume.md`;
     - Botão para alterar status (`nova`, `salva`, `aplicada`, `entrevista`, `descartada`) persistindo no `jobs_index.json`;
     - Botão sob demanda para gerar pacote de candidatura em uma vaga que ficou abaixo do corte.

---

## 10. Resiliência, Custos & Testes

- **Salvamento incremental por vaga:** erros pontuais (timeout de LLM, rate limit) registram o erro na vaga sem abortar o restante do lote.
- **Retry com backoff exponencial** em chamadas HTTP (Apify/Adzuna) e LLM.
- **Cache de currículo:** evita reprocessamento repetido do PDF/DOCX.
- **Suite de testes (`pytest`):**
  - Testes unitários 100% offline para normalização, deduplicação cruzada (Apify + Adzuna), motor de score/dealbreakers, persistência atômica no JSON e geração de PDF ATS-friendly.
  - Teste de integração ponta a ponta em modo `--dry-run` (com mock opcional de LLM).

---

## 11. Plano de Implementação (Fases)

1. **Fase 1 — Fundação & Configuração:** estrutura do pacote Python (`pyproject.toml`), carregamento de `.env` e YAMLs, modelos Pydantic e `index_store.py`.
2. **Fase 2 — Coleta & Deduplicação:** interface `BaseCollector`, coletores `apify_linkedin`, `apify_indeed`, `adzuna`, `dry_run` + normalizador/deduplicador cruzado + fixtures.
3. **Fase 3 — Perfil & Scoring:** leitura de currículo (PDF/DOCX/MD) com cache SHA-256 e motor determinístico de score/dealbreakers.
4. **Fase 4 — Agentes CrewAI & Flow:** implementação dos agentes (`Job Parser`, `Profile Matcher`, `Career Analyst`, `Application Assistant`), `CrewAI Flow` com corte de score e salvamento incremental.
5. **Fase 5 — Renderização & PDF:** geração de `summary.md`, `analysis.md`, `application_pack.md`, `tailored_resume.md` e `tailored_resume.pdf` (template HTML/CSS ATS-friendly).
6. **Fase 6 — CLI, Streamlit & Testes:** CLI completa, dashboard Streamlit (busca, vaga avulsa, ranking, status e download de PDF) e suite `pytest`.
