# DESIGN — Design de Interface, CLI, Relatórios e Currículo PDF (`AI_Job_Hunter`)

## 1. Princípios de Design

1. **Clareza orientada à decisão:** o usuário deve bater o olho em uma vaga e saber em 5 segundos: *Score*, *Recomendação*, *Principais Gaps* e *se o pacote + PDF já estão prontos*.
2. **Transparência total:** mostrar sempre os sub-scores da rubrica e quais *dealbreakers* dispararam — nunca uma "nota mágica" sem explicação.
3. **Zero fricção na candidatura:** copiar a mensagem do LinkedIn / cover letter e baixar o `tailored_resume.pdf` em 1 clique.
4. **Compatibilidade ATS em primeiro lugar:** o currículo PDF prioriza legibilidade para parsers automáticos (ATS) e recrutadores, sem elementos gráficos decorativos que quebrem extração de texto.

---

## 2. Dashboard Local em Streamlit (`ai-job-hunter ui`)

Layout `wide`, organizado em **sidebar global de contexto** + **3 abas principais**.

### Sidebar Global
- Resumo do perfil carregado (nome extraído do currículo, arquivo atual, status do cache).
- Indicadores rápidos: Total de vagas indexadas, Recomendadas (`>= corte`), Aplicadas, Novas.
- Status das chaves configuradas (Apify, Adzuna, LLM — apenas ícones OK/Ausente, sem exibir segredos).

### Aba 1 — Executar Busca
- **Controles:**
  - Checkboxes individuais por fonte: `Apify LinkedIn`, `Apify Indeed`, `Adzuna API`, `Modo Dry-Run (mock)`.
  - Sliders/inputs: `Limite de vagas por fonte` (padrão YAML), `Score mínimo para Application Assistant` (padrão `70`), checkbox `Forçar reanálise de vagas já vistas`.
- **Execução:**
  - Botão primário `Iniciar Busca e Análise`.
  - Barra de progresso por vaga (`Processando 4/12: Senior Python Engineer @ Empresa X`) + área expansível de logs em tempo real.
  - Card final com resumo da rodada (coletadas, deduplicadas, analisadas, recomendadas, erros) e link/atalho para a aba de Ranking.

### Aba 2 — Vaga Avulsa
- Formulário direto para oportunidades encontradas fora da busca automática:
  - `Título da vaga` (obrigatório)
  - `Empresa` (obrigatório)
  - `Localização / Modalidade` (opcional)
  - `URL da vaga` (opcional)
  - `Descrição completa da vaga` (textarea obrigatório)
  - Checkbox `Gerar pacote de candidatura mesmo abaixo do score mínimo`
- Botão `Analisar Vaga` -> exibe o resultado estruturado imediatamente na própria tela e persiste no `jobs_index.json` + `outputs/`.

### Aba 3 — Ranking & Análises
- **Barra de Filtros:**
  - Slider `Score mínimo` (0–100)
  - Multiselect `Fonte` (`apify_linkedin`, `apify_indeed`, `adzuna`, `manual`, `dry_run`)
  - Multiselect `Modalidade` (`remote`, `hybrid`, `onsite`, `unknown`)
  - Multiselect `Recomendação` (`strong_apply`, `apply`, `consider`, `skip`)
  - Multiselect `Status` (`nova`, `salva`, `aplicada`, `entrevista`, `descartada`)
  - Busca textual por título/empresa/tecnologia
- **Lista / Tabela Ranqueada:** ordenada por `final_score` descendente, com badges visuais:
  - `>= 80`: Verde (`Forte`)
  - `70–79`: Azul/Verde-claro (`Recomendada`)
  - `50–69`: Amarelo (`Avaliar`)
  - `< 50` ou *dealbreaker*: Vermelho (`Descartar`)
- **Painel de Detalhes da Vaga Selecionada:**
  - **Cabeçalho:** Título, Empresa, Modalidade, Salário (se informado), Idioma detectado, Link externo da vaga e seletor rápido de **Status** (salva automaticamente no JSON).
  - **Bloco de Score:** Nota final + 4 barras de progresso com os sub-scores (`Stack Técnica`, `Senioridade/Experiência`, `Domínio`, `Idioma/Modalidade`) + alertas vermelhos caso haja *dealbreakers*.
  - **Sub-aba "Análise de Carreira (PT-BR)":** Resumo executivo, Pontos Fortes, Gaps/Riscos, Dicas de Mitigação e Veredito do `Career Analyst`.
  - **Sub-aba "Requisitos Extraídos":** Skills obrigatórias (marcando quais você tem vs quais faltam), desejáveis e tecnologias.
  - **Sub-aba "Pacote de Candidatura":**
    - Se já gerado: botões de download para `tailored_resume.pdf` e `tailored_resume.md`, lista de palavras-chave ATS e ajustes sugeridos, blocos copiáveis (`st.code`) da **Carta de Apresentação** e da **Mensagem para Recrutador no LinkedIn**, mais prévia do currículo adaptado em Markdown.
    - Se ainda não gerado (vaga abaixo do corte): botão sob demanda `Gerar Pacote de Candidatura e PDF Agora`.

---

## 3. Design da CLI (`ai-job-hunter`)

Construída com **Typer + Rich**, com saída limpa em tabelas coloridas e barras de progresso:

| Comando | Uso | Saída |
| :--- | :--- | :--- |
| `ai-job-hunter run` | `--dry-run`, `--source <nome>`, `--limit <n>`, `--min-score <n>`, `--force` | Barra de progresso por fonte e por vaga + tabela final ranqueada + caminho do `summary.md`. |
| `ai-job-hunter analyze-text` | `--title`, `--company`, `--file` (ou stdin), `--url`, `--force-pack` | Painel Rich com score, análise PT-BR e caminhos dos artefatos salvos. |
| `ai-job-hunter list` | `--min-score`, `--status`, `--source`, `--limit` | Tabela Rich ordenada por score com status e flag de PDF disponível. |
| `ai-job-hunter set-status` | `<job_id> <status>` | Confirmação de atualização no `jobs_index.json`. |
| `ai-job-hunter ui` | `--port 8501` | Inicia o Dashboard Streamlit local. |

---

## 4. Design do Currículo PDF ATS-Friendly (`templates/resume_ats.html`)

### Diretrizes ATS
- **Layout:** 1 coluna única, sem caixas flutuantes, sem barras laterais, sem gráficos de barras para skills e sem ícones de fonte customizada (que viram caracteres corrompidos em parsers ATS).
- **Formato de página:** A4 (`210mm x 297mm`), margens de `14mm–16mm`.
- **Tipografia:** Fonte sans-serif limpa e universal (`Helvetica`, `Arial`, `DejaVu Sans`), tamanho `10pt` para corpo, `11pt` negrito em caixa alta com linha divisória sutil para títulos de seção, `18pt` negrito para o nome.
- **Paleta:** Preto/grafite escuro (`#1A1A1A`) para texto, azul-marinho discreto (`#1E3A5F`) para nome e cabeçalhos de seção, cinza médio (`#555555`) para datas e metadados.

### Estrutura Padrão de Seções (localizada no idioma da vaga)
1. **Cabeçalho:** Nome completo, Headline direcionada à vaga, Contatos em linha única separados por `|` (E-mail, Telefone, LinkedIn, GitHub, Localização).
2. **Resumo Profissional / Professional Summary:** 3–4 linhas destacando aderência exata à vaga.
3. **Competências Técnicas / Technical Skills:** agrupadas por categoria (ex.: *Languages*, *AI & LLMs*, *Backend & Cloud*), priorizando as palavras-chave da vaga presentes na experiência real do candidato.
4. **Experiência Profissional / Experience:** ordem cronológica reversa, `Cargo — Empresa | Local | Período`, seguido de 3–5 bullets de impacto reescritos para destacar realizações relevantes à vaga.
5. **Projetos Relevantes / Projects** *(opcional, se constar no currículo original)*
6. **Formação Acadêmica / Education**
7. **Idiomas & Certificações / Languages & Certifications**

---

## 5. Design dos Relatórios Markdown

- **`outputs/YYYY-MM-DD/summary.md`**: cabeçalho com data, fontes executadas e estatísticas da rodada + tabela Markdown ranqueada com links relativos para cada `analysis.md` e `tailored_resume.pdf`.
- **`analysis.md` (PT-BR)**: metadados da vaga, tabela de sub-scores da rubrica, alertas de *dealbreakers*, lista de skills atendidas vs faltantes e parecer completo do `Career Analyst`.
- **`application_pack.md` (idioma da vaga)**: palavras-chave ATS prioritárias, tabela de ajustes recomendados no currículo, carta de apresentação e mensagem curta para LinkedIn.
