"""Modelos Pydantic para vagas brutas e vagas estruturadas (Job Parser)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field

JobSource = Literal["apify_linkedin", "apify_indeed", "adzuna", "dry_run", "manual"]
WorkMode = Literal["remote", "hybrid", "onsite", "unknown"]
Seniority = Literal["intern", "junior", "mid", "senior", "staff", "lead", "unknown"]


def utc_now_iso() -> str:
    """Retorna timestamp atual em formato ISO-8601 UTC."""
    return datetime.now(timezone.utc).isoformat()


class RawJob(BaseModel):
    """Schema unificado para vagas coletadas de qualquer fonte."""

    job_id: str
    dedup_key: str
    source: JobSource
    source_id: str | None = None
    title: str
    company: str
    location: str | None = None
    work_mode: WorkMode = "unknown"
    salary_raw: str | None = None
    description: str
    url: str | None = None
    canonical_url: str | None = None
    posted_at: str | None = None
    collected_at: str = Field(default_factory=utc_now_iso)
    raw_metadata: dict[str, Any] = Field(default_factory=dict)


class ParsedJob(BaseModel):
    """Saída estruturada do agente Job Parser."""

    detected_language: str = Field(
        default="en",
        description="Código ISO-639-1 do idioma principal da vaga (ex.: pt, en, es).",
    )
    seniority: Seniority = Field(
        default="unknown",
        description="Nível de senioridade explícito na vaga ou 'unknown' se não informado.",
    )
    work_mode: WorkMode = Field(
        default="unknown",
        description="Modalidade de trabalho explícita (remote, hybrid, onsite ou unknown).",
    )
    salary_min: float | None = Field(
        default=None,
        description="Valor mínimo de salário informado explicitamente (mensal ou conforme moeda/período).",
    )
    salary_max: float | None = Field(
        default=None,
        description="Valor máximo de salário informado explicitamente.",
    )
    salary_currency: str | None = Field(
        default=None,
        description="Moeda do salário quando informada (ex.: BRL, USD, EUR).",
    )
    salary_period: Literal["monthly", "yearly", "hourly", "unknown"] = Field(
        default="unknown",
        description="Periodicidade do salário quando informada.",
    )
    required_skills: list[str] = Field(
        default_factory=list,
        description="Requisitos técnicos e competências obrigatórias explícitas na vaga.",
    )
    nice_to_have_skills: list[str] = Field(
        default_factory=list,
        description="Requisitos desejáveis / diferenciais explícitos na vaga.",
    )
    technologies: list[str] = Field(
        default_factory=list,
        description="Lista limpa de tecnologias, linguagens, frameworks e ferramentas citadas.",
    )
    key_responsibilities: list[str] = Field(
        default_factory=list,
        description="Principais responsabilidades do cargo.",
    )
    language_requirements: list[str] = Field(
        default_factory=list,
        description="Requisitos de idioma explícitos (ex.: Inglês avançado, Português fluente).",
    )
    summary_pt: str = Field(
        default="",
        description="Resumo objetivo da vaga em Português (PT-BR), em 2 a 3 frases.",
    )
