"""Modelos Pydantic para o pacote de candidatura e currículo adaptado."""

from __future__ import annotations

from pydantic import BaseModel, Field

from ai_job_hunter.models.profile import EducationItem, ProjectItem


class ResumeAdjustment(BaseModel):
    """Sugestão concreta de ajuste no currículo para aderência ATS."""

    section: str
    original_focus: str
    suggested_rewrite: str
    reason: str


class TailoredExperience(BaseModel):
    """Experiência real do candidato refraseada com foco na vaga-alvo."""

    role: str
    company: str
    location: str | None = None
    period: str
    bullets: list[str] = Field(default_factory=list)


class TailoredResume(BaseModel):
    """Currículo completo adaptado para a vaga (100% fiel às experiências reais)."""

    full_name: str
    headline: str
    email: str | None = None
    phone: str | None = None
    location: str | None = None
    linkedin: str | None = None
    github: str | None = None
    portfolio: str | None = None
    professional_summary: str
    skill_groups: dict[str, list[str]] = Field(default_factory=dict)
    experiences: list[TailoredExperience] = Field(default_factory=list)
    projects: list[ProjectItem] = Field(default_factory=list)
    education: list[EducationItem] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list)


class ApplicationPackage(BaseModel):
    """Saída estruturada do agente Application Assistant (no idioma da vaga)."""

    output_language: str = Field(
        description="Código ISO-639-1 do idioma utilizado nos materiais (ex.: pt, en, es)."
    )
    ats_keywords_to_highlight: list[str] = Field(default_factory=list)
    resume_adjustments: list[ResumeAdjustment] = Field(default_factory=list)
    cover_letter: str
    linkedin_recruiter_message: str
    tailored_resume: TailoredResume
