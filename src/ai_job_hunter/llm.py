"""Fábrica de instâncias LLM (LiteLLM via CrewAI) para perfis FAST e SMART."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ai_job_hunter.config import EnvSettings

if TYPE_CHECKING:
    from crewai import LLM


def build_llm(model_name: str, temperature: float = 0.2) -> "LLM":
    """Instancia um objeto crewai.LLM sem expor credenciais em logs."""
    from crewai import LLM

    return LLM(model=model_name, temperature=temperature)


def get_fast_llm(env: EnvSettings, temperature: float = 0.1) -> "LLM":
    """Retorna o modelo rápido/econômico (Job Parser e extração de currículo)."""
    return build_llm(env.llm_fast, temperature=temperature)


def get_smart_llm(env: EnvSettings, temperature: float = 0.25) -> "LLM":
    """Retorna o modelo mais capaz (Profile Matcher, Career Analyst, Application Assistant)."""
    return build_llm(env.llm_smart, temperature=temperature)
