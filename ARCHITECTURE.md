# ARCHITECTURE — Arquitetura Técnica (`AI_Job_Hunter`)

## 1. Visão Arquitetural

O **AI_Job_Hunter** segue uma arquitetura **modular em camadas orientada a fluxo (CrewAI Flows)**, onde código Python determinístico controla I/O, normalização, deduplicação, matemática de score, persistência e renderização de arquivos, enquanto agentes LLM (CrewAI) concentram-se exclusivamente em extração semântica, avaliação qualitativa e geração de texto.

```mermaid
flowchart LR
    subgraph Interfaces
        CLI["CLI (Typer + Rich)"]
        UI["Dashboard (Streamlit)"]
    end

    subgraph Orchestration["Orquestração (CrewAI Flow)"]
        FLOW["JobHunterFlow"]
        SCORE["Scoring Engine\n(Python)"]
    end

    subgraph Collectors["Camada de Coleta Plugável"]
        C1["ApifyLinkedInCollector"]
        C2["ApifyIndeedCollector"]
        C3["AdzunaCollector"]
        C4["DryRunCollector"]
        C5["ManualJobAdapter"]
        NORM["Normalizer & Cross-Source Dedup"]
    end

    subgraph Agents["Agentes CrewAI (LiteLLM)"]
        A2["Job Parser (LLM_FAST)"]
        A3["Profile Matcher (LLM_SMART)"]
        A4["Career Analyst (LLM_SMART)"]
        A5["Application Assistant (LLM_SMART)"]
    end

    subgraph StorageRendering["Persistência & Artefatos"]
        PROF["Resume Loader + SHA-256 Cache"]
        IDX["IndexStore (data/jobs_index.json)"]
        MD["Markdown Writer"]
        PDF["ATS PDF Generator (Jinja2 + xhtml2pdf)"]
    end

    CLI --> FLOW
    UI --> FLOW
    UI --> IDX
    CLI --> IDX

    C1 & C2 & C3 & C4 & C5 --> NORM --> FLOW
    PROF --> FLOW
    FLOW --> A2 --> SCORE
    FLOW --> A3 --> SCORE
    SCORE --> A4 --> FLOW
    FLOW -- "score >= corte & should_apply" --> A5 --> FLOW
    FLOW --> IDX
    FLOW --> MD
    FLOW --> PDF
```

## 2. Sequência de Execução de uma Rodada

```mermaid
sequenceDiagram
    participant U as Usuário (CLI / Streamlit)
    participant F as JobHunterFlow
    participant P as ProfileExtractor
    participant C as Collectors + Dedup
    participant I as IndexStore (JSON)
    participant LLM as CrewAI Agents
    participant R as Renderers (MD + PDF)

    U->>F: run(sources, limit, min_score, dry_run)
    F->>P: load_and_extract(resume_path)
    P-->>F: CandidateProfile (cache SHA-256)
    F->>C: collect_all(enabled_sources)
    C-->>F: list[RawJob] normalizados e deduplicados entre fontes
    F->>I: filter_unseen(raw_jobs, force=False)
    I-->>F: new_jobs[]

    loop Para cada vaga em new_jobs (isolada com try/except)
        F->>LLM: Job Parser (LLM_FAST) -> ParsedJob
        F->>F: Check dealbreakers objetivos
        F->>LLM: Profile Matcher (LLM_SMART) -> MatchDimensionScores
        F->>F: ScoringEngine.compute() -> MatchResult (0..100)
        F->>LLM: Career Analyst (LLM_SMART) -> CareerAnalysis (PT-BR)
        opt final_score >= min_score e should_apply e sem bloqueio
            F->>LLM: Application Assistant (LLM_SMART) -> ApplicationPackage (idioma da vaga)
            F->>R: render_tailored_resume_pdf()
        end
        F->>R: save_job_artifacts(raw, parsed, eval, md, pack, pdf)
        F->>I: upsert_atomic(JobIndexEntry)
    end

    F->>R: write_run_summary(outputs/YYYY-MM-DD/summary.md)
    F-->>U: RunReport (totais, erros, ranking)
```

## 3. Responsabilidades por Módulo

### 3.1 `config.py` e `llm.py`
- Carrega `.env` (`pydantic-settings`) e valida `config/search.yaml` + `config/profile.yaml` na inicialização (falha rápida com mensagens claras caso falte alguma chave obrigatória para uma fonte habilitada).
- `llm.py` instancia dois clientes `crewai.LLM` sobre LiteLLM:
  - `get_fast_llm()` (`LLM_FAST`): baixa temperatura (`0.1`), usado em extração estruturada (`Job Parser` e extração inicial de currículo).
  - `get_smart_llm()` (`LLM_SMART`): temperatura moderada (`0.2` para Matcher/Analyst, `0.4` para Application Assistant).

### 3.2 `collectors/` (Arquitetura Plugável)
- **`base.py`**: define o protocolo/classe abstrata `BaseCollector`:
  ```python
  class BaseCollector(ABC):
      source_name: str
      @abstractmethod
      def collect(self, source_config: dict) -> list[RawJob]: ...
  ```
- **`apify_linkedin.py` & `apify_indeed.py`**: usam `apify-client` chamando o `actor_id` configurado no YAML (Actors públicos sem cookies/login) com timeout configurável e mapeamento defensivo de campos (porque Actors diferentes variam nomes de chaves como `jobTitle`/`title`, `companyName`/`company`).
- **`adzuna.py`**: cliente REST via `httpx` para `https://api.adzuna.com/v1/api/jobs/{country}/search/{page}` com paginação até `max_items`, retry em 429/5xx e mapeamento para `RawJob`.
- **`dry_run.py`**: lê `fixtures/sample_jobs.json`.
- **`normalizer.py`**:
  1. Limpa URLs removendo parâmetros de tracking (`utm_*`, `trk`, `refId`, `trackingId`, etc.) para gerar `canonical_url`.
  2. Gera `dedup_key = sha256(normalize(company) + "|" + normalize(title) + "|" + normalize(location_bucket))`.
  3. Deduplica dentro do lote escolhendo a entrada com maior tamanho de descrição (`len(description)`) e agregando `merged_sources`.

### 3.3 `profile/`
- **`loader.py`**: extrai texto limpo de `.pdf` (`pypdf`), `.docx` (`python-docx`) e `.md`/`.txt`.
- **`extractor.py`**: calcula `sha256` do conteúdo; se presente em `data/resume_cache.json`, retorna o `CandidateProfile` em cache. Caso contrário, chama `LLM_FAST` com schema Pydantic e salva o cache atomicamente.

### 3.4 `scoring/engine.py`
- 100% determinístico e coberto por testes unitários.
- Recebe `ParsedJob`, `MatchDimensionScores` e `ProfileConfig`.
- Valida soma de pesos (normaliza automaticamente se necessário, avisando em log).
- Aplica regras de *dealbreakers*:
  - Modalidade proibida (ex.: `work_mode == "onsite"` fora de `allowed_work_modes`);
  - Palavras-chave excluídas no título ou requisitos;
  - Salário máximo informado explicitamente abaixo de `min_salary_monthly_brl` (quando mesma moeda e configurado).
- Produz `MatchResult` com `raw_score`, `dealbreaker_penalty`, `final_score` (clamp `0..100`), `dealbreaker_flags` e `blocked_by_dealbreaker`.

### 3.5 `crew/`
- **`agents.py`** e **`tasks.py`**: constroem os agentes e tasks com `output_pydantic` para contratos fortes.
- **`flow.py`**: implementa `JobHunterFlow(Flow[FlowState])`:
  - `collect_jobs` -> `filter_seen_jobs` -> `process_jobs` -> `generate_summary`.
  - Também expõe métodos unitários (`process_single_job(raw_job)` e `generate_application_package_for_existing(job_id)`) reutilizados tanto na análise de **vaga avulsa** quanto no botão "Gerar Pacote Mesmo Assim" do Streamlit.

### 3.6 `rendering/`
- **`markdown_writer.py`**: gera arquivos legíveis (`summary.md`, `analysis.md`, `application_pack.md`, `tailored_resume.md`).
- **`pdf_generator.py`**: renderiza `templates/resume_ats.html` com `Jinja2` e converte para PDF via `xhtml2pdf` (100% Python sobre ReportLab, sem dependências GTK no Windows).

### 3.7 `storage/index_store.py`
- Gerencia `data/jobs_index.json` com:
  - Lock simples / escrita atômica (`jobs_index.json.tmp` -> `os.replace`);
  - Consultas em memória por `job_id`, `canonical_url` e `dedup_key`;
  - Atualização de `status` e caminho de artefatos gerados sob demanda.

## 4. Resiliência & Tratamento de Erros

- **Isolamento por fonte:** se o Adzuna falhar (ex.: 503 ou credencial inválida), o erro é logado e reportado no resumo, mas os coletores do Apify continuam normalmente.
- **Isolamento por vaga:** exceções de parsing/LLM em uma vaga registram um relatório de erro na rodada sem abortar as demais vagas.
- **Salvamento incremental:** cada vaga concluída grava imediatamente sua pasta em `outputs/` e atualiza `data/jobs_index.json`.
- **Retry com backoff exponencial:** aplicado via `tenacity` nas chamadas HTTP externas (Apify/Adzuna) e chamadas LLM transitórias (rate limit/timeout).

## 5. Registros de Decisão Arquitetural (ADRs)

| ADR | Decisão | Motivação | Trade-off |
| :--- | :--- | :--- | :--- |
| **ADR-01** | CrewAI Flows híbrido (código + agentes por vaga) | Evita estouro de contexto, reduz custo de tokens e torna deduplicação/scoring 100% previsíveis | Menos "autonomia livre" de agentes na etapa de coleta |
| **ADR-02** | Apify (Actors públicos sem login) + Adzuna API oficial | Reduz risco de bloqueio de conta no LinkedIn e aumenta cobertura com segunda fonte independente | Actors públicos podem ocasionalmente omitir dados que exigem login |
| **ADR-03** | Dois perfis de LLM (`LLM_FAST` e `LLM_SMART`) via LiteLLM | Otimiza custo sem perder qualidade na análise de carreira e redação | Requer configurar 2 nomes de modelo no `.env` |
| **ADR-04** | Persistência local em JSON + pastas de artefatos | Zero setup, transparência total, versionamento/backup trivial | Não indicado para concorrência multi-usuário pesada (fora de escopo da v1) |
| **ADR-05** | PDF via Jinja2 HTML/CSS + `xhtml2pdf` | Funciona nativamente no Windows sem instalar GTK/Cairo (dor comum do WeasyPrint) e gera PDF limpo ATS-friendly | Suporte CSS mais restrito que Chromium/Playwright (suficiente para layout ATS 1 coluna) |
