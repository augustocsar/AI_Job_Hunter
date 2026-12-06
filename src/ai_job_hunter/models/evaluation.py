"""Modelos Pydantic para avaliação, scoring, análise de carreira e índice local."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from ai_job_hunter.models.job import JobSource, WorkMode, utc_now_iso

RecommendationLevel = Literal["strong_apply", "apply", "consider", "skip"]
JobStatus = Literal["nova", "salva", "aplicada", "entrevista", "descartada"]


class MatchDimensionScores(BaseModel):
    """Saída estruturada do agente Profile Matcher (4 dimensões independentes)."""

    technical_stack_score: float = Field(ge=0.0, le=100.0)
    technical_stack_reason: str
    seniority_experience_score: float = Field(ge=0.0, le=100.0)
    seniority_experience_reason: str
    domain_responsibilities_score: float = Field(ge=0.0, le=100.0)
    domain_responsibilities_reason: str
    language_culture_mode_score: float = Field(ge=0.0, le=100.0)
    language_culture_mode_reason: str
    matched_skills: list[str] = Field(default_factory=list)
    missing_required_skills: list[str] = Field(default_factory=list)
    missing_nice_to_have_skills: list[str] = Field(default_factory=list)


class MatchResult(BaseModel):
    """Resultado determinístico do motor de scoring (scoring/engine.py)."""

    dimensions: MatchDimensionScores
    weights_used: dict[str, float]
    raw_score: float = Field(ge=0.0, le=100.0)
    dealbreaker_flags: list[str] = Field(default_factory=list)
    dealbreaker_penalty_applied: float = Field(default=0.0, ge=0.0)
    blocked_by_dealbreaker: bool = False
    final_score: float = Field(ge=0.0, le=100.0)


class CareerAnalysis(BaseModel):
    """Saída estruturada do agente Career Analyst (sempre em PT-BR)."""

    recommendation: RecommendationLevel
    should_apply: bool
    executive_summary: str
    strengths: list[str] = Field(default_factory=list)
    gaps_and_risks: list[str] = Field(default_factory=list)
    mitigation_tips: list[str] = Field(default_factory=list)
    verdict_rationale: str


class JobEvaluation(BaseModel):
    """Consolidação da avaliação de uma vaga salva em evaluation.json."""

    job_id: str
    match_result: MatchResult
    career_analysis: CareerAnalysis
    evaluated_at: str = Field(default_factory=utc_now_iso)


class JobIndexEntry(BaseModel):
    """Registro persistido em data/jobs_index.json para deduplicação e UI."""

    job_id: str
    dedup_key: str
    canonical_url: str | None = None
    url: str | None = None
    source: JobSource
    merged_sources: list[str] = Field(default_factory=list)
    title: str
    company: str
    location: str | None = None
    work_mode: WorkMode = "unknown"
    detected_language: str = "unknown"
    final_score: float = 0.0
    recommendation: RecommendationLevel = "skip"
    should_apply: bool = False
    dealbreaker_flags: list[str] = Field(default_factory=list)
    status: JobStatus = "nova"
    run_date: str
    output_dir: str
    has_application_pack: bool = False
    pdf_path: str | None = None
    created_at: str = Field(default_factory=utc_now_iso)
    updated_at: str = Field(default_factory=utc_now_iso)
