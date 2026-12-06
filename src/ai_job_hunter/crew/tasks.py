"""Definição das Tasks CrewAI com contratos Pydantic (output_pydantic)."""

from __future__ import annotations

import json

from crewai import Agent, Task

from ai_job_hunter.models.application import ApplicationPackage
from ai_job_hunter.models.evaluation import CareerAnalysis, MatchDimensionScores, MatchResult
from ai_job_hunter.models.job import ParsedJob, RawJob
from ai_job_hunter.models.profile import CandidateProfile, PreferencesConfig

LANGUAGE_LABELS = {
    "pt": "Português (PT-BR)",
    "en": "English",
    "es": "Español",
    "fr": "Français",
    "de": "Deutsch",
}


def _compact_profile_json(profile: CandidateProfile) -> str:
    data = profile.model_dump(mode="json", exclude={"raw_text"})
    return json.dumps(data, ensure_ascii=False, indent=2)


def build_job_parser_task(agent: Agent, raw_job: RawJob) -> Task:
    """Task do Agent 2 — Job Parser -> ParsedJob."""
    return Task(
        description=(
            "Analise os dados da vaga abaixo e extraia um objeto ParsedJob limpo e estruturado.\n"
            "REGRAS:\n"
            "- Detecte o idioma principal da descrição (código ISO-639-1: 'pt', 'en', 'es', etc.).\n"
            "- Se salário, senioridade ou modalidade não estiverem explícitos, use None ou 'unknown'.\n"
            "- Separe claramente required_skills (obrigatórios) de nice_to_have_skills (desejáveis).\n"
            "- Escreva summary_pt SEMPRE em Português (PT-BR), em 2 a 3 frases objetivas.\n\n"
            f"TÍTULO: {raw_job.title}\n"
            f"EMPRESA: {raw_job.company}\n"
            f"LOCALIZAÇÃO: {raw_job.location or 'Não informada'}\n"
            f"MODALIDADE (metadado): {raw_job.work_mode}\n"
            f"SALÁRIO (metadado): {raw_job.salary_raw or 'Não informado'}\n"
            f"DESCRIÇÃO:\n{raw_job.description}"
        ),
        expected_output="Objeto ParsedJob estruturado sem campos inventados.",
        agent=agent,
        output_pydantic=ParsedJob,
    )


def build_profile_matcher_task(
    agent: Agent,
    raw_job: RawJob,
    parsed_job: ParsedJob,
    profile: CandidateProfile,
    preferences: PreferencesConfig,
) -> Task:
    """Task do Agent 3 — Profile Matcher -> MatchDimensionScores."""
    return Task(
        description=(
            "Compare objetivamente o CandidateProfile com a vaga abaixo e atribua notas de 0 a 100 "
            "nas 4 dimensões independentes:\n"
            "1. technical_stack_score: aderência entre skills/tecnologias exigidas e o perfil real.\n"
            "2. seniority_experience_score: compatibilidade de senioridade e profundidade de experiência.\n"
            "3. domain_responsibilities_score: alinhamento com responsabilidades e domínio da vaga.\n"
            "4. language_culture_mode_score: aderência a idiomas exigidos, modalidade e preferências.\n\n"
            "REGRAS:\n"
            "- NÃO tente calcular nota final ponderada.\n"
            "- Justifique cada nota citando evidências concretas do perfil e da vaga.\n"
            "- Liste matched_skills, missing_required_skills e missing_nice_to_have_skills.\n\n"
            f"VAGA ({raw_job.title} @ {raw_job.company}):\n"
            f"{json.dumps(parsed_job.model_dump(mode='json'), ensure_ascii=False, indent=2)}\n\n"
            f"PREFERÊNCIAS DO CANDIDATO:\n"
            f"{json.dumps(preferences.model_dump(mode='json'), ensure_ascii=False, indent=2)}\n\n"
            f"PERFIL DO CANDIDATO:\n{_compact_profile_json(profile)}"
        ),
        expected_output="Objeto MatchDimensionScores com 4 notas (0-100), justificativas e listas de skills.",
        agent=agent,
        output_pydantic=MatchDimensionScores,
    )


def build_career_analyst_task(
    agent: Agent,
    raw_job: RawJob,
    parsed_job: ParsedJob,
    profile: CandidateProfile,
    match_result: MatchResult,
) -> Task:
    """Task do Agent 4 — Career Analyst -> CareerAnalysis (sempre em PT-BR)."""
    return Task(
        description=(
            "Com base na vaga, no perfil do candidato e no MatchResult calculado em código, "
            "produza uma análise crítica de carreira em PORTUGUÊS (PT-BR).\n\n"
            "REGRAS:\n"
            "- Escreva 100% em Português (PT-BR), mesmo que a vaga esteja em outro idioma.\n"
            "- Se blocked_by_dealbreaker for True, defina should_apply=False e recommendation='skip', "
            "explicando claramente os dealbreakers violados.\n"
            "- Seja sincero e crítico: use 'strong_apply' apenas para aderência excelente, 'apply' para "
            "boas oportunidades, 'consider' para casos limítrofes e 'skip' quando não compensar.\n"
            "- Aponte forças concretas, lacunas/riscos reais e dicas práticas de mitigação.\n\n"
            f"VAGA: {raw_job.title} @ {raw_job.company} ({raw_job.location or 'N/A'})\n"
            f"RESUMO DA VAGA: {parsed_job.summary_pt}\n\n"
            f"MATCH RESULT (calculado em código):\n"
            f"{json.dumps(match_result.model_dump(mode='json'), ensure_ascii=False, indent=2)}\n\n"
            f"PERFIL DO CANDIDATO:\n{_compact_profile_json(profile)}"
        ),
        expected_output="Objeto CareerAnalysis sincero e estratégico escrito integralmente em PT-BR.",
        agent=agent,
        output_pydantic=CareerAnalysis,
    )


def build_application_assistant_task(
    agent: Agent,
    raw_job: RawJob,
    parsed_job: ParsedJob,
    profile: CandidateProfile,
    match_result: MatchResult,
    career_analysis: CareerAnalysis,
) -> Task:
    """Task do Agent 5 — Application Assistant -> ApplicationPackage (no idioma da vaga)."""
    lang_code = (parsed_job.detected_language or "en").lower()[:2]
    lang_name = LANGUAGE_LABELS.get(lang_code, lang_code)

    return Task(
        description=(
            f"Prepare o pacote completo de candidatura e o currículo adaptado (TailoredResume) "
            f"no idioma da vaga: **{lang_name}** (`output_language='{lang_code}'`).\n\n"
            "REGRA ABSOLUTA ANTI-ALUCINAÇÃO (CRÍTICO):\n"
            "- PROIBIDO inventar empresas, cargos, datas/períodos, métricas numéricas, formações, "
            "certificações ou tecnologias que NÃO constem no CandidateProfile abaixo.\n"
            "- PERMITIDO reordenar experiências e skills por relevância para a vaga, refrasear bullets "
            "destacando impacto real já documentado e adotar a terminologia exata da vaga para "
            "tecnologias que o candidato efetivamente domina.\n\n"
            "ENTREGAS OBRIGATÓRIAS (em " + lang_name + "):\n"
            "1. ats_keywords_to_highlight: palavras-chave ATS prioritárias presentes na vaga e compatíveis com o perfil.\n"
            "2. resume_adjustments: lista de ajustes concretos (seção, foco original, reescrita sugerida, motivo).\n"
            "3. cover_letter: carta de apresentação direta, personalizada para a empresa e sem clichês vazios.\n"
            "4. linkedin_recruiter_message: mensagem curta (máximo ~500 caracteres) pronta para abordar recrutador.\n"
            "5. tailored_resume: currículo completo estruturado pronto para renderização ATS em 1 coluna, "
            "preservando contatos, experiências reais, formação, projetos e idiomas do candidato.\n\n"
            f"VAGA ALVO: {raw_job.title} @ {raw_job.company}\n"
            f"DADOS EXTRAÍDOS DA VAGA:\n"
            f"{json.dumps(parsed_job.model_dump(mode='json'), ensure_ascii=False, indent=2)}\n\n"
            f"SKILLS ATENDIDAS / FALTANTES:\n"
            f"Matched: {match_result.dimensions.matched_skills}\n"
            f"Missing required: {match_result.dimensions.missing_required_skills}\n\n"
            f"PONTOS FORTES E DICAS DO CAREER ANALYST:\n"
            f"Forças: {career_analysis.strengths}\n"
            f"Mitigação: {career_analysis.mitigation_tips}\n\n"
            f"PERFIL REAL DO CANDIDATO (ÚNICA FONTE DE VERDADE):\n"
            f"{_compact_profile_json(profile)}"
        ),
        expected_output=(
            f"Objeto ApplicationPackage completo em {lang_name}, 100% fiel ao CandidateProfile."
        ),
        agent=agent,
        output_pydantic=ApplicationPackage,
    )
