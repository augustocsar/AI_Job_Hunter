"""Modelos Pydantic para perfil do candidato e configurações YAML/.env."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

from ai_job_hunter.models.job import WorkMode


class ExperienceItem(BaseModel):
    """Experiência profissional documentada no currículo original."""

    role: str
    company: str
    location: str | None = None
    period: str
    highlights: list[str] = Field(default_factory=list)
    technologies: list[str] = Field(default_factory=list)


class EducationItem(BaseModel):
    """Formação acadêmica documentada no currículo original."""

    degree: str
    institution: str
    period: str | None = None


class ProjectItem(BaseModel):
    """Projeto relevante documentado no currículo original."""

    name: str
    description: str
    technologies: list[str] = Field(default_factory=list)
    link: str | None = None


class CandidateProfile(BaseModel):
    """Perfil estruturado extraído fielmente do currículo do candidato."""

    full_name: str = "Candidato"
    headline: str = ""
    email: str | None = None
    phone: str | None = None
    location: str | None = None
    linkedin: str | None = None
    github: str | None = None
    portfolio: str | None = None
    summary: str = ""
    seniority_level: str = "unknown"
    years_of_experience: float | None = None
    skills: list[str] = Field(default_factory=list)
    skill_groups: dict[str, list[str]] = Field(default_factory=dict)
    experiences: list[ExperienceItem] = Field(default_factory=list)
    projects: list[ProjectItem] = Field(default_factory=list)
    education: list[EducationItem] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list)
    raw_text: str = ""


class PreferencesConfig(BaseModel):
    """Preferências e regras rígidas (dealbreakers) definidas em config/profile.yaml."""

    target_roles: list[str] = Field(default_factory=list)
    allowed_work_modes: list[WorkMode] = Field(default_factory=lambda: ["remote", "hybrid"])
    min_salary_monthly_brl: float | None = None
    languages: dict[str, str] = Field(default_factory=lambda: {"pt": "native", "en": "advanced"})
    excluded_keywords: list[str] = Field(default_factory=list)


class ScoringWeights(BaseModel):
    """Pesos da rubrica de 4 dimensões para o cálculo ponderado em código."""

    technical_stack: float = Field(default=0.40, ge=0.0)
    seniority_experience: float = Field(default=0.25, ge=0.0)
    domain_responsibilities: float = Field(default=0.20, ge=0.0)
    language_culture_mode: float = Field(default=0.15, ge=0.0)

    @model_validator(mode="after")
    def validate_positive_sum(self) -> "ScoringWeights":
        total = (
            self.technical_stack
            + self.seniority_experience
            + self.domain_responsibilities
            + self.language_culture_mode
        )
        if total <= 0:
            raise ValueError("A soma dos pesos de scoring deve ser maior que zero.")
        return self

    def normalized(self) -> dict[str, float]:
        """Retorna os pesos normalizados somando 1.0."""
        total = (
            self.technical_stack
            + self.seniority_experience
            + self.domain_responsibilities
            + self.language_culture_mode
        )
        return {
            "technical_stack": self.technical_stack / total,
            "seniority_experience": self.seniority_experience / total,
            "domain_responsibilities": self.domain_responsibilities / total,
            "language_culture_mode": self.language_culture_mode / total,
        }


class ScoringConfig(BaseModel):
    """Configuração de score mínimo, pesos e política de dealbreakers."""

    min_score_to_apply: float = Field(default=70.0, ge=0.0, le=100.0)
    weights: ScoringWeights = Field(default_factory=ScoringWeights)
    dealbreaker_policy: Literal["penalize_and_block", "skip_before_llm"] = "penalize_and_block"
    dealbreaker_penalty: float = Field(default=35.0, ge=0.0, le=100.0)


class ProfileConfig(BaseModel):
    """Estrutura raiz de config/profile.yaml."""

    resume_path: str = "data/meu_curriculo.pdf"
    preferences: PreferencesConfig = Field(default_factory=PreferencesConfig)
    scoring: ScoringConfig = Field(default_factory=ScoringConfig)


class ApifyLinkedInQuery(BaseModel):
    keywords: str
    location: str = "Brazil"
    remote_only: bool = True


class ApifyLinkedInSourceConfig(BaseModel):
    enabled: bool = True
    actor_id: str = "curious_coder/linkedin-jobs-scraper"
    timeout_secs: int = 180
    max_items: int = 15
    queries: list[ApifyLinkedInQuery] = Field(default_factory=list)


class ApifyIndeedQuery(BaseModel):
    keywords: str
    country: str = "BR"
    location: str = "Remote"


class ApifyIndeedSourceConfig(BaseModel):
    enabled: bool = True
    actor_id: str = "misceres/indeed-scraper"
    timeout_secs: int = 180
    max_items: int = 15
    queries: list[ApifyIndeedQuery] = Field(default_factory=list)


class AdzunaQuery(BaseModel):
    what: str
    where: str = ""


class AdzunaSourceConfig(BaseModel):
    enabled: bool = True
    country: str = "br"
    max_days_old: int = 7
    max_items: int = 15
    queries: list[AdzunaQuery] = Field(default_factory=list)


class SearchDefaultsConfig(BaseModel):
    max_jobs_per_source: int = 15
    posted_within_days: int = 7


class SearchSourcesConfig(BaseModel):
    apify_linkedin: ApifyLinkedInSourceConfig = Field(default_factory=ApifyLinkedInSourceConfig)
    apify_indeed: ApifyIndeedSourceConfig = Field(default_factory=ApifyIndeedSourceConfig)
    adzuna: AdzunaSourceConfig = Field(default_factory=AdzunaSourceConfig)


class SearchConfig(BaseModel):
    """Estrutura raiz de config/search.yaml."""

    defaults: SearchDefaultsConfig = Field(default_factory=SearchDefaultsConfig)
    sources: SearchSourcesConfig = Field(default_factory=SearchSourcesConfig)
