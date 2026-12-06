# MEMORY — Decisões, Restrições e Contexto Persistente (`AI_Job_Hunter`)

Este arquivo registra decisões de design e restrições fechadas com o usuário para evitar retrabalho ou desvios entre sessões.

---

## Decisões Confirmadas (Sessão de Alinhamento — 2026-12-06)

1. **Idioma da comunicação e documentação:** Português (PT-BR).
2. **Orquestração:** Arquitetura híbrida com **CrewAI Flows** — coleta, normalização, deduplicação e cálculo final de score em Python determinístico; agentes LLM (`Job Parser`, `Profile Matcher`, `Career Analyst`) rodando vaga a vaga com saída estruturada (Pydantic); `Application Assistant` acionado apenas para vagas recomendadas acima do score mínimo (padrão `>= 70`).
3. **Fontes de coleta (v1) — configuráveis individualmente:**
   - **Apify (Actors públicos, sem cookies/login do LinkedIn):** LinkedIn + Indeed, com `actor_id` configurável no YAML.
   - **Adzuna (API oficial):** segunda fonte independente via REST.
   - **Modo `--dry-run`:** fixtures JSON locais para testes sem gasto de créditos.
   - **Vaga avulsa:** entrada manual colando descrição (e URL opcional) via Streamlit/CLI.
   - Todas as fontes devem normalizar para o mesmo JSON (`RawJob`) e passar por **deduplicação cruzada** (entre fontes e contra o histórico).
4. **Entrada de perfil:** Currículo em PDF, DOCX ou Markdown (com cache por SHA-256) + YAML de preferências, filtros de busca, pesos da rubrica e *dealbreakers*.
5. **Estratégia de LLM:** LiteLLM configurável via `.env` com 2 perfis — `LLM_FAST` (Parser/extração) e `LLM_SMART` (Matcher/Analyst/Assistant), começando pronto para Gemini ou OpenAI.
6. **Scoring:** Rubrica estruturada (`0–100`) com 4 dimensões pontuadas separadamente pelo `Profile Matcher`, média ponderada calculada em código via YAML + penalidade/bloqueio de *dealbreakers*.
7. **Entregas e idiomas do `Application Assistant`:**
   - Análise do `Career Analyst`: sempre em **PT-BR**.
   - Materiais de candidatura (`Application Assistant`): no **idioma da vaga** — ajustes concretos no currículo (bullets + ATS), carta de apresentação, mensagem curta para recrutador no LinkedIn **e currículo completo adaptado em Markdown + PDF**.
   - **Regra anti-alucinação estrita:** nunca inventar experiências, empresas, datas ou skills inexistentes no currículo original.
8. **Layout do currículo PDF:** Template limpo, 1 coluna, 100% **ATS-friendly**, gerado via template HTML/CSS editável (`templates/resume_ats.html`).
9. **Persistência:** Apenas arquivos locais (sem banco de dados) — índice JSON (`data/jobs_index.json`) para deduplicação, metadados e status (`nova`, `salva`, `aplicada`, `entrevista`, `descartada`) + pastas organizadas em `outputs/YYYY-MM-DD/`.
10. **Interface e operação:** **CLI** + **Dashboard local em Streamlit**, executados **sob demanda** (sem agendamento/cron ou notificações externas na v1).

---

## Restrições Técnicas & Cuidados Conhecidos

- **Ambiente alvo:** Windows (PowerShell 5.1).
  - Evitar WeasyPrint por depender de bibliotecas nativas GTK/Pango/Cairo no Windows; preferir `xhtml2pdf` (puro Python sobre ReportLab) com HTML/CSS compatível.
  - Usar `encoding="utf-8"` explícito em todas as operações de leitura/escrita de arquivo para evitar problemas de codepage (`cp1252`) no Windows.
- **Actors públicos do Apify:** formatos de payload podem variar se o usuário trocar o `actor_id` no YAML — os mapeadores devem aceitar aliases comuns de campos com fallback seguro.
- **Salvamento incremental:** nunca esperar o fim de todo o lote para persistir resultados; salvar cada vaga + atualizar `jobs_index.json` atomicamente ao término de cada iteração.
- **Funil rápido (Fast-Fail) & Velocidade (2026-12-06):**
  - Priorização de IPv4 (`net.py`) para evitar timeouts de ~3 min por requisição em redes Windows com IPv6 quebrado.
  - `Job Parser` e `Profile Matcher` rodam em `LLM_FAST` (`gemini-3.5-flash-lite`) em paralelo (`max_workers=3`).
  - **Descarte imediato pós-Matcher:** vagas abaixo do `min_score_to_apply` ou bloqueadas por *dealbreaker* são descartadas sem chamar `Career Analyst` nem `Application Assistant` (mas ficam registradas no índice com opção de gerar pacote sob demanda no UI).
  - Fallback automático de `LLM_SMART` -> `LLM_FAST` em caso de `503 UNAVAILABLE` / sobrecarga na API do Gemini.
