# AGENTS — Guia para Agentes de Desenvolvimento & Especificação dos Agentes CrewAI

Este documento tem duas seções:
1. **Instruções operacionais para agentes de código (AI Coding Agents)** trabalhando neste repositório.
2. **Especificação dos 5 agentes CrewAI** que compõem o produto `AI_Job_Hunter`.

---

## Parte 1 — Instruções para Agentes de Desenvolvimento neste Repositório

### Leitura Obrigatória Antes de Alterar Código
- Leia [SPEC.md](./SPEC.md) e [ARCHITECTURE.md](./ARCHITECTURE.md) para contratos e arquitetura.
- Consulte [MEMORY.md](./MEMORY.md) para restrições já decididas (não reverter decisões sem validação do usuário).
- Atualize [STATUS.md](./STATUS.md) ao concluir cada fase ou marco relevante.

### Convenções de Engenharia
- **Linguagem & Tipagem:** Python 3.11+, type hints obrigatórios em todas as funções públicas, contratos estruturados com **Pydantic v2**.
- **Separação determinística vs LLM:**
  - Nunca delegar deduplicação, cálculo matemático de score ponderado, validação de *dealbreakers* ou escrita em disco para um LLM.
  - Todo agente LLM deve retornar `output_pydantic` validado.
- **Compatibilidade Windows:**
  - Usar `pathlib.Path` sempre (nunca concatenar caminhos com `/` ou `\` manualmente).
  - Evitar bibliotecas com dependências nativas problemáticas no Windows (ex.: não introduzir WeasyPrint/GTK para PDF).
  - Escrita de arquivos JSON deve ser atômica (`.tmp` + `os.replace`) e sempre com `encoding="utf-8"`.
- **Segurança & Higiene:**
  - Nunca commitar `.env`, `config/search.yaml`, `config/profile.yaml`, `data/` ou `outputs/`.
  - Nunca logar chaves de API (`APIFY_API_TOKEN`, `ADZUNA_APP_KEY`, `GEMINI_API_KEY`, `OPENAI_API_KEY`).
- **Testes:**
  - Toda alteração em `collectors/normalizer.py`, `scoring/engine.py`, `storage/index_store.py` ou `rendering/pdf_generator.py` exige testes unitários offline em `tests/` passando via `pytest`.
  - Nunca fazer chamadas reais pagas ao Apify ou LLMs dentro da suíte automatizada de testes.

---

## Parte 2 — Especificação dos 5 Agentes do Produto (`AI_Job_Hunter`)

### 1. Job Collector *(Flow Step determinístico em Python)*
- **Papel:** Coletar vagas nas fontes habilitadas (`apify_linkedin`, `apify_indeed`, `adzuna`, `dry_run` ou `manual`), normalizar para `RawJob` e executar deduplicação cruzada.
- **Por que não usa LLM:** As APIs do Apify e Adzuna já entregam JSON; manter esta etapa em código elimina custo de tokens, garante previsibilidade e evita perda de campos.

### 2. Job Parser *(Agente CrewAI — `LLM_FAST`)*
- **Role:** Especialista em Extração de Requisitos de Vagas
- **Goal:** Transformar descrições não estruturadas de vagas em um objeto `ParsedJob` limpo, preciso e livre de ruído de marketing.
- **Idioma de entrada:** Qualquer idioma da vaga.
- **Contrato de saída (`ParsedJob`):** `detected_language`, `seniority`, `work_mode`, `salary_min/max/currency`, `required_skills`, `nice_to_have_skills`, `technologies`, `key_responsibilities`, `language_requirements`, `summary_pt`.
- **Restrição:** Se um dado (como salário ou senioridade) não estiver explícito na vaga, preencher como `None` ou `"unknown"` — nunca adivinhar.

### 3. Profile Matcher *(Agente CrewAI — `LLM_SMART`)*
- **Role:** Avaliador Técnico de Aderência Candidato-Vaga
- **Goal:** Comparar objetivamente o `CandidateProfile` com o `ParsedJob` e atribuir notas de `0 a 100` em 4 dimensões independentes, listando evidências concretas e skills faltantes.
- **Contrato de saída (`MatchDimensionScores`):**
  - `technical_stack_score` + `technical_stack_reason`
  - `seniority_experience_score` + `seniority_experience_reason`
  - `domain_responsibilities_score` + `domain_responsibilities_reason`
  - `language_culture_mode_score` + `language_culture_mode_reason`
  - `matched_skills`, `missing_required_skills`, `missing_nice_to_have_skills`
- **Restrição:** Não calcular o score final ponderado no prompt (isso é responsabilidade do `scoring/engine.py`).

### 4. Career Analyst *(Agente CrewAI — `LLM_SMART`)*
- **Role:** Consultor Estratégico de Carreira
- **Goal:** Analisar o `MatchResult` (incluindo sub-scores e *dealbreakers*) para orientar o candidato se vale investir tempo na candidatura, apontando forças reais, lacunas críticas e como mitigá-las.
- **Idioma obrigatório de saída:** **Português (PT-BR)**.
- **Contrato de saída (`CareerAnalysis`):** `recommendation` (`strong_apply | apply | consider | skip`), `should_apply`, `executive_summary`, `strengths`, `gaps_and_risks`, `mitigation_tips`, `verdict_rationale`.
- **Restrição:** Ser sincero e crítico — não incentivar candidaturas fracas só para agradar o usuário.

### 5. Application Assistant *(Agente CrewAI — `LLM_SMART`)*
- **Condição de ativação:** Somente quando `final_score >= min_score_to_apply` e `should_apply == True` e `blocked_by_dealbreaker == False` (ou disparo manual pelo usuário).
- **Role:** Especialista em Otimização ATS e Redação de Candidaturas
- **Goal:** Preparar um pacote completo de candidatura personalizado e um currículo adaptado pronto para envio, maximizando relevância ATS sem comprometer a veracidade.
- **Idioma obrigatório de saída:** **Mesmo idioma detectado na vaga** (`ParsedJob.detected_language`).
- **Contrato de saída (`ApplicationPackage`):** `output_language`, `ats_keywords_to_highlight`, `resume_adjustments`, `cover_letter`, `linkedin_recruiter_message`, `tailored_resume` (`TailoredResume`).
- **Regra absoluta anti-alucinação:**
  - **PROIBIDO** inventar empresas, cargos, períodos, números/métricas, formações, certificações ou tecnologias que não constem no `CandidateProfile`.
  - **PERMITIDO** reordenar experiências/skills por relevância, refrasear bullets com foco em impacto real já documentado e adotar sinônimos exatos da vaga para tecnologias que o candidato efetivamente domina.
