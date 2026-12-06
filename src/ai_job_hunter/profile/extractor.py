"""Extração estruturada de CandidateProfile com cache por SHA-256."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from ai_job_hunter.config import EnvSettings
from ai_job_hunter.llm import get_fast_llm
from ai_job_hunter.models.profile import CandidateProfile
from ai_job_hunter.profile.loader import compute_text_sha256, load_resume_text
from ai_job_hunter.storage.index_store import atomic_write_json

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
LINKEDIN_RE = re.compile(r"(https?://)?(www\.)?linkedin\.com/in/[A-Za-z0-9_-]+", re.IGNORECASE)
GITHUB_RE = re.compile(r"(https?://)?(www\.)?github\.com/[A-Za-z0-9_-]+", re.IGNORECASE)


def _read_cache(cache_path: Path) -> dict[str, Any]:
    if not cache_path.exists():
        return {}
    try:
        return json.loads(cache_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def extract_profile_heuristic(raw_text: str) -> CandidateProfile:
    """Extrator leve offline usado como fallback quando não há LLM configurado."""
    lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
    full_name = lines[0].lstrip("#").strip() if lines else "Candidato"
    headline = lines[1].lstrip("#").strip() if len(lines) > 1 else ""

    email_match = EMAIL_RE.search(raw_text)
    linkedin_match = LINKEDIN_RE.search(raw_text)
    github_match = GITHUB_RE.search(raw_text)

    known_skills = [
        "Python",
        "FastAPI",
        "Django",
        "Pydantic",
        "CrewAI",
        "LangChain",
        "LangGraph",
        "Docker",
        "Kubernetes",
        "PostgreSQL",
        "SQL",
        "AWS",
        "GCP",
        "Streamlit",
        "Git",
        "RAG",
        "LLM",
        "OpenAI",
        "Gemini",
        "TypeScript",
        "React",
        "Node.js",
        "pytest",
        "REST",
    ]
    lower_text = raw_text.lower()
    detected_skills = [skill for skill in known_skills if skill.lower() in lower_text]

    return CandidateProfile(
        full_name=full_name[:100],
        headline=headline[:150],
        email=email_match.group(0) if email_match else None,
        linkedin=linkedin_match.group(0) if linkedin_match else None,
        github=github_match.group(0) if github_match else None,
        summary=" ".join(lines[1:4])[:500],
        skills=detected_skills,
        skill_groups={"Detected": detected_skills} if detected_skills else {},
        raw_text=raw_text,
    )


def _extract_profile_with_llm(raw_text: str, env: EnvSettings) -> CandidateProfile:
    from crewai import Agent, Crew, Process, Task

    llm = get_fast_llm(env, temperature=0.05)
    extractor_agent = Agent(
        role="Especialista em Estruturação Fiel de Currículos",
        goal=(
            "Extrair todas as informações reais do currículo do candidato em JSON estruturado, "
            "sem inventar ou omitir experiências, empresas, períodos, projetos ou tecnologias."
        ),
        backstory=(
            "Você é um engenheiro de dados especializado em parsing preciso de currículos. "
            "Jamais inventa dados ausentes: se um campo não existir no texto, retorna None ou lista vazia."
        ),
        llm=llm,
        verbose=False,
        allow_delegation=False,
    )
    task = Task(
        description=(
            "Converta o currículo abaixo em um objeto CandidateProfile fiel e completo.\n"
            "REGRAS OBRIGATÓRIAS:\n"
            "- Não invente empresas, cargos, datas, métricas, certificações ou skills.\n"
            "- Preserve fielmente nomes de empresas, cargos e períodos.\n"
            "- Agrupe skills em skill_groups quando possível e liste todas em skills.\n"
            "- Deixe raw_text vazio (será preenchido automaticamente pelo sistema).\n\n"
            f"CURRÍCULO ORIGINAL:\n{raw_text}"
        ),
        expected_output="Objeto CandidateProfile estruturado e 100% fiel ao texto original.",
        agent=extractor_agent,
        output_pydantic=CandidateProfile,
    )
    crew = Crew(
        agents=[extractor_agent],
        tasks=[task],
        process=Process.sequential,
        verbose=False,
    )
    result = crew.kickoff()
    if result.pydantic is not None:
        profile = result.pydantic
    else:
        profile = CandidateProfile.model_validate_json(result.raw)
    return profile.model_copy(update={"raw_text": raw_text})


def load_candidate_profile(
    resume_path: Path,
    cache_path: Path,
    env: EnvSettings | None = None,
    use_llm: bool = True,
    force_refresh: bool = False,
) -> tuple[CandidateProfile, bool]:
    """Carrega e extrai o currículo usando cache por SHA-256.

    Retorna (CandidateProfile, cache_hit).
    """
    raw_text = load_resume_text(resume_path)
    content_hash = compute_text_sha256(raw_text)
    cache = _read_cache(cache_path)

    if not force_refresh and content_hash in cache:
        cached = CandidateProfile.model_validate(cache[content_hash])
        return cached.model_copy(update={"raw_text": raw_text}), True

    if use_llm and env is not None and env.has_llm_key_for_model(env.llm_fast):
        profile = _extract_profile_with_llm(raw_text, env)
    else:
        profile = extract_profile_heuristic(raw_text)

    cache[content_hash] = profile.model_dump(mode="json")
    atomic_write_json(cache_path, cache)
    return profile, False
