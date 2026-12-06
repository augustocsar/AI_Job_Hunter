"""Definição dos 4 agentes LLM CrewAI conforme especificação em AGENTS.md."""

from __future__ import annotations

from crewai import Agent

from ai_job_hunter.config import EnvSettings
from ai_job_hunter.llm import get_fast_llm, get_smart_llm


def build_job_parser_agent(env: EnvSettings) -> Agent:
    """Agent 2 — Job Parser (LLM_FAST)."""
    return Agent(
        role="Especialista em Extração de Requisitos de Vagas",
        goal=(
            "Transformar descrições não estruturadas de vagas (em qualquer idioma) em um "
            "objeto ParsedJob limpo, preciso e livre de ruído de marketing."
        ),
        backstory=(
            "Você é um analista técnico rigoroso especializado em decompor descrições de vagas "
            "de tecnologia. Você nunca adivinha dados ausentes: se salário, senioridade ou "
            "modalidade não estiverem explícitos, retorna None ou 'unknown'."
        ),
        llm=get_fast_llm(env, temperature=0.1),
        verbose=False,
        allow_delegation=False,
    )


def build_profile_matcher_agent(env: EnvSettings) -> Agent:
    """Agent 3 — Profile Matcher (LLM_FAST para triagem rápida e descarte imediato)."""
    return Agent(
        role="Avaliador Técnico de Aderência Candidato-Vaga",
        goal=(
            "Comparar objetivamente o perfil real do candidato com a vaga estruturada, "
            "atribuindo notas de 0 a 100 em 4 dimensões independentes com evidências concretas."
        ),
        backstory=(
            "Você é um Engineering Manager experiente em triagem técnica justa e baseada em "
            "evidências. Você pontua cada dimensão isoladamente sem tentar calcular médias finais "
            "(isso é feito em código) e identifica exatamente quais requisitos são atendidos ou faltantes."
        ),
        llm=get_fast_llm(env, temperature=0.15),
        verbose=False,
        allow_delegation=False,
    )


def build_career_analyst_agent(env: EnvSettings, use_fast_llm: bool = False) -> Agent:
    """Agent 4 — Career Analyst (LLM_SMART com fallback para LLM_FAST, saída em PT-BR)."""
    llm = get_fast_llm(env, temperature=0.25) if use_fast_llm else get_smart_llm(env, temperature=0.25)
    return Agent(
        role="Consultor Estratégico de Carreira",
        goal=(
            "Analisar o MatchResult (sub-scores, gaps e dealbreakers) para orientar o candidato "
            "em Português (PT-BR) se vale investir tempo na candidatura, apontando forças reais, "
            "riscos e estratégias de mitigação."
        ),
        backstory=(
            "Você é um mentor de carreira direto, honesto e estratégico. Você não incentiva "
            "candidaturas fracas para agradar o usuário; prioriza o retorno sobre o tempo investido "
            "e sempre responde integralmente em Português do Brasil (PT-BR)."
        ),
        llm=llm,
        verbose=False,
        allow_delegation=False,
    )


def build_application_assistant_agent(env: EnvSettings, use_fast_llm: bool = False) -> Agent:
    """Agent 5 — Application Assistant (LLM_SMART com fallback para LLM_FAST, no idioma da vaga)."""
    llm = get_fast_llm(env, temperature=0.35) if use_fast_llm else get_smart_llm(env, temperature=0.35)
    return Agent(
        role="Especialista em Otimização ATS e Redação de Candidaturas",
        goal=(
            "Preparar um pacote completo de candidatura personalizado e um currículo adaptado "
            "pronto para envio no idioma da vaga, maximizando relevância ATS com 100% de veracidade."
        ),
        backstory=(
            "Você é um especialista sênior em recrutamento técnico, ATS e escrita persuasiva. "
            "REGRA ABSOLUTA ANTI-ALUCINAÇÃO: você JAMAIS inventa empresas, cargos, datas, métricas, "
            "formações, certificações ou tecnologias que não existam no currículo original do candidato. "
            "Você apenas reordena, destaca evidências reais e adapta a terminologia para aderência ATS."
        ),
        llm=llm,
        verbose=False,
        allow_delegation=False,
    )
