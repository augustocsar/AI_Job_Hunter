# PRD — Product Requirements Document (`AI_Job_Hunter`)

## 1. Problema

Buscar vagas qualificadas manualmente em múltiplas plataformas (LinkedIn, Indeed, agregadores) consome horas com tarefas repetitivas:
- Filtrar vagas duplicadas ou desalinhadas (presencial quando se busca remoto, senioridade incompatível, stack diferente);
- Ler descrições longas para descobrir se vale a pena aplicar;
- Adaptar o currículo (palavras-chave ATS e destaque de experiências reais) e escrever uma apresentação específica para cada oportunidade promissora.

## 2. Objetivo do Produto

Construir um assistente local, sob demanda e transparente que automatize a **coleta, triagem, análise crítica e preparação de materiais de candidatura**, mantendo o candidato no controle total da decisão final e sem inventar experiências falsas no currículo.

## 3. Persona & Contexto de Uso

- **Usuário:** Profissional de tecnologia (uso pessoal local no Windows) buscando oportunidades no Brasil e/ou internacionais.
- **Frequência de uso:** Sob demanda (via CLI ou Dashboard Streamlit), além de análise pontual de vagas encontradas manualmente.
- **Restrições do usuário:**
  - Controle explícito de custos de API (Apify e LLM);
  - Sem risco de bloqueio da conta do LinkedIn (nada de scraping autenticado com cookies);
  - Sem necessidade de infraestrutura pesada ou banco de dados externo na v1.

## 4. Escopo da v1

### Dentro do Escopo (In Scope)
- Coleta de vagas via **Apify** (Actors públicos para LinkedIn e Indeed) e **API oficial do Adzuna**, cada fonte configurável individualmente.
- Modo `--dry-run` com fixtures locais para testes sem custo de coleta.
- Entrada manual de **vaga avulsa** (colar descrição + metadados opcionais) no Streamlit e na CLI.
- Normalização de todas as fontes para um schema JSON único e **deduplicação cruzada** (entre fontes e entre execuções).
- Leitura automática de currículo em PDF, DOCX ou Markdown (com cache) + configuração de preferências, pesos e *dealbreakers* em YAML.
- Pipeline multi-agente com **CrewAI Flows** (Parser, Matcher, Analyst e Application Assistant condicional).
- Scoring estruturado (`0–100`) com sub-scores ponderados e regras de *dealbreakers*.
- Análise completa em **PT-BR** e pacote de candidatura no **idioma da vaga** (ajustes ATS, cover letter, mensagem LinkedIn e **currículo completo adaptado em Markdown + PDF ATS-friendly**).
- Armazenamento 100% em arquivos locais (`data/jobs_index.json` + pastas `outputs/YYYY-MM-DD/`).
- Controle de status por vaga (`nova`, `salva`, `aplicada`, `entrevista`, `descartada`).
- Interface dupla: **CLI** + **Dashboard local em Streamlit**.

### Fora do Escopo na v1 (Out of Scope)
- Submissão automática de candidaturas (*auto-apply* / preenchimento automático de formulários).
- Scraping autenticado com login/cookies do LinkedIn.
- Banco de dados remoto (PostgreSQL/Supabase) ou deploy em nuvem.
- Agendamento automático em background (cron/Task Scheduler) e envio por Telegram/WhatsApp/E-mail.
- Suporte multi-usuário / autenticação.

## 5. Requisitos Funcionais

| ID | Requisito | Critério de Aceite |
| :--- | :--- | :--- |
| **RF-01** | Coleta multi-fonte configurável | Ativar/desativar `apify_linkedin`, `apify_indeed` e `adzuna` independentemente via `config/search.yaml`, respeitando limites por fonte. |
| **RF-02** | Normalização & deduplicação cruzada | Vagas idênticas vindas de fontes diferentes ou de execuções anteriores são deduplicadas por URL canônica e chave semântica (`empresa + cargo + localização`), preservando a descrição mais completa. |
| **RF-03** | Modo Dry-Run | `ai-job-hunter run --dry-run` executa a pipeline completa usando `fixtures/sample_jobs.json` sem chamadas externas ao Apify/Adzuna. |
| **RF-04** | Análise de vaga avulsa | Usuário consegue colar título, empresa, URL (opcional) e descrição via Streamlit ou CLI e receber a mesma avaliação e artefatos da busca automática. |
| **RF-05** | Leitura e cache de currículo | Sistema lê PDF, DOCX ou Markdown e faz cache da versão estruturada pelo hash SHA-256 do arquivo. |
| **RF-06** | Extração estruturada (`Job Parser`) | Cada vaga gera um `ParsedJob` validado com skills obrigatórias, desejáveis, tecnologias, senioridade, modalidade, salário (se informado) e idioma detectado. |
| **RF-07** | Scoring determinístico + Dealbreakers | Sub-scores de 4 dimensões são combinados por pesos do YAML; violações de *dealbreakers* aplicam penalidade e bloqueiam disparo automático do `Application Assistant`. |
| **RF-08** | Análise personalizada em PT-BR | `Career Analyst` produz resumo executivo, pontos fortes, gaps/riscos, dicas de mitigação e recomendação (`strong_apply`, `apply`, `consider`, `skip`) sempre em PT-BR. |
| **RF-09** | Pacote de candidatura condicional | Para vagas com `score >= min_score` e `should_apply == True` (ou sob demanda no UI), gera ajustes ATS, cover letter, mensagem LinkedIn e currículo completo adaptado no idioma da vaga. |
| **RF-10** | Regra anti-alucinação no currículo | O currículo adaptado nunca inventa empresas, cargos, datas, certificações ou tecnologias inexistentes no currículo original. |
| **RF-11** | Geração de PDF ATS-friendly | Currículo adaptado é salvo em `.md` e `.pdf` (1 coluna, template HTML/CSS editável) pronto para envio. |
| **RF-12** | Persistência, ranking e status | Índice JSON local armazena histórico e permite filtrar, inspecionar e atualizar status (`nova` -> `aplicada`, etc.) no Dashboard Streamlit e na CLI. |

## 6. Requisitos Não-Funcionais

| ID | Categoria | Requisito |
| :--- | :--- | :--- |
| **RNF-01** | Custo | Separar modelo rápido (`LLM_FAST`) para extração e modelo forte (`LLM_SMART`) para raciocínio/escrita; acionar `Application Assistant` apenas acima do corte. |
| **RNF-02** | Resiliência | Salvamento incremental por vaga + escrita atômica no `jobs_index.json`; falha em uma vaga não interrompe o restante do lote. |
| **RNF-03** | Portabilidade Windows | Todas as dependências (inclusive geração de PDF) devem funcionar nativamente no Windows sem exigir bibliotecas nativas frágeis (como GTK). |
| **RNF-04** | Extensibilidade | Adicionar uma nova fonte de vagas deve exigir apenas implementar `BaseCollector` e registrá-la na configuração. |
| **RNF-05** | Auditabilidade | Cada decisão de score deve registrar sub-scores, pesos usados, justificativas e flags de *dealbreakers* em JSON. |
| **RNF-06** | Segurança de credenciais | Chaves de API residem exclusivamente em `.env` (ignorado no git) e nunca aparecem em logs ou relatórios. |
| **RNF-07** | Testabilidade | Componentes determinísticos (normalização, deduplicação, scoring, índice JSON, geração de PDF) devem ser 100% testáveis offline via `pytest`. |

## 7. Fluxos Principais do Usuário

### Fluxo A — Rodada de Busca Sob Demanda
1. Usuário abre o Streamlit (ou roda `ai-job-hunter run`) e escolhe fontes e limite de vagas.
2. Sistema coleta, normaliza, deduplica e processa apenas vagas novas, salvando cada uma ao concluir.
3. Ao final, gera `outputs/YYYY-MM-DD/summary.md` e exibe o ranking no Dashboard.
4. Usuário filtra por `score >= 70`, lê a análise em PT-BR, revisa o pacote de candidatura, baixa o `tailored_resume.pdf` e marca a vaga como `aplicada`.

### Fluxo B — Vaga Avulsa
1. Usuário encontra uma vaga interessante manualmente e cola a descrição na aba "Vaga Avulsa" do Streamlit.
2. Sistema executa do `Job Parser` em diante e exibe imediatamente score, gaps e (se aplicável) o pacote + PDF pronto para download.

## 8. Critérios de Sucesso da v1

- Rodar uma busca combinada (Apify LinkedIn + Apify Indeed + Adzuna) sem duplicatas entre fontes.
- Processar 15 vagas mantendo custo controlado (nenhum pacote gerado para vagas abaixo do corte).
- Gerar currículos PDF legíveis, bem formatados e 100% fiéis às experiências reais do candidato.
- Permitir gerenciar todo o funil diário a partir do Dashboard Streamlit local sem precisar editar arquivos JSON na mão.
