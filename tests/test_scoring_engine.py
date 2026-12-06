"""Testes unitários offline para o motor determinístico de scoring e dealbreakers."""

from ai_job_hunter.collectors.normalizer import build_raw_job
from ai_job_hunter.models.evaluation import CareerAnalysis, MatchDimensionScores
from ai_job_hunter.models.job import ParsedJob
from ai_job_hunter.models.profile import PreferencesConfig, ProfileConfig, ScoringConfig, ScoringWeights
from ai_job_hunter.scoring.engine import (
    compute_match_result,
    should_trigger_application_assistant,
)


def _sample_dimensions(
    tech: float = 90.0,
    sen: float = 80.0,
    dom: float = 70.0,
    lang: float = 100.0,
) -> MatchDimensionScores:
    return MatchDimensionScores(
        technical_stack_score=tech,
        technical_stack_reason="Boa aderência técnica.",
        seniority_experience_score=sen,
        seniority_experience_reason="Senioridade compatível.",
        domain_responsibilities_score=dom,
        domain_responsibilities_reason="Domínio compatível.",
        language_culture_mode_score=lang,
        language_culture_mode_reason="Idioma e modalidade compatíveis.",
        matched_skills=["Python", "FastAPI"],
    )


def test_weighted_score_calculation_no_dealbreakers() -> None:
    raw = build_raw_job(
        source="adzuna",
        title="AI Engineer",
        company="Acme",
        work_mode="remote",
        description="Python, FastAPI, LLMs.",
    )
    parsed = ParsedJob(detected_language="en", work_mode="remote", seniority="senior")
    cfg = ProfileConfig(
        preferences=PreferencesConfig(allowed_work_modes=["remote", "hybrid"]),
        scoring=ScoringConfig(
            min_score_to_apply=70.0,
            weights=ScoringWeights(
                technical_stack=0.40,
                seniority_experience=0.25,
                domain_responsibilities=0.20,
                language_culture_mode=0.15,
            ),
        ),
    )

    result = compute_match_result(raw, parsed, _sample_dimensions(), cfg)
    # 90*0.40 + 80*0.25 + 70*0.20 + 100*0.15 = 36 + 20 + 14 + 15 = 85.0
    assert result.raw_score == 85.0
    assert result.final_score == 85.0
    assert not result.blocked_by_dealbreaker
    assert result.dealbreaker_flags == []


def test_dealbreaker_onsite_and_excluded_keyword_penalizes_and_blocks() -> None:
    raw = build_raw_job(
        source="apify_indeed",
        title="Estágio Java Presencial Obrigatório",
        company="Legacy Corp",
        work_mode="onsite",
        description="Vaga presencial obrigatório para estágio em Java.",
    )
    parsed = ParsedJob(detected_language="pt", work_mode="onsite", seniority="intern")
    cfg = ProfileConfig(
        preferences=PreferencesConfig(
            allowed_work_modes=["remote"],
            excluded_keywords=["estágio", "presencial obrigatório"],
        ),
        scoring=ScoringConfig(dealbreaker_penalty=35.0),
    )

    result = compute_match_result(raw, parsed, _sample_dimensions(tech=80, sen=80, dom=80, lang=80), cfg)
    assert result.raw_score == 80.0
    assert result.blocked_by_dealbreaker is True
    assert len(result.dealbreaker_flags) == 3
    assert result.final_score == 45.0

    ca = CareerAnalysis(
        recommendation="apply",
        should_apply=True,
        executive_summary="Teste",
        verdict_rationale="Teste",
    )
    assert should_trigger_application_assistant(result, ca, cfg.scoring) is False
    assert should_trigger_application_assistant(result, ca, cfg.scoring, force_pack=True) is True


def test_salary_dealbreaker_converts_yearly_brl_to_monthly() -> None:
    raw = build_raw_job(
        source="adzuna",
        title="Backend Python",
        company="Startup X",
        work_mode="remote",
        description="Python remoto.",
    )
    parsed = ParsedJob(
        detected_language="pt",
        work_mode="remote",
        salary_min=72000.0,
        salary_max=96000.0,  # 8.000/mês
        salary_currency="BRL",
        salary_period="yearly",
    )
    cfg = ProfileConfig(
        preferences=PreferencesConfig(
            allowed_work_modes=["remote"],
            min_salary_monthly_brl=10000.0,
        ),
        scoring=ScoringConfig(dealbreaker_penalty=30.0),
    )
    result = compute_match_result(raw, parsed, _sample_dimensions(tech=80, sen=80, dom=80, lang=80), cfg)
    assert result.blocked_by_dealbreaker is True
    assert any("abaixo do mínimo" in flag for flag in result.dealbreaker_flags)
    assert result.final_score == 50.0
