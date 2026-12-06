"""Motor determinístico de scoring ponderado e validação de dealbreakers."""

from __future__ import annotations

from ai_job_hunter.collectors.normalizer import normalize_text
from ai_job_hunter.models.evaluation import (
    CareerAnalysis,
    MatchDimensionScores,
    MatchResult,
)
from ai_job_hunter.models.job import ParsedJob, RawJob, WorkMode
from ai_job_hunter.models.profile import PreferencesConfig, ProfileConfig, ScoringConfig


def resolve_effective_work_mode(raw_job: RawJob, parsed_job: ParsedJob) -> WorkMode:
    """Prefere a modalidade extraída pelo Parser; cai para o metadado do RawJob se unknown."""
    if parsed_job.work_mode != "unknown":
        return parsed_job.work_mode
    return raw_job.work_mode


def evaluate_dealbreakers(
    raw_job: RawJob,
    parsed_job: ParsedJob,
    preferences: PreferencesConfig,
) -> list[str]:
    """Avalia regras rígidas (dealbreakers) de forma 100% determinística."""
    flags: list[str] = []

    effective_mode = resolve_effective_work_mode(raw_job, parsed_job)
    if (
        preferences.allowed_work_modes
        and effective_mode != "unknown"
        and effective_mode not in preferences.allowed_work_modes
    ):
        allowed = ", ".join(preferences.allowed_work_modes)
        flags.append(f"Modalidade incompatível: vaga '{effective_mode}' (permitidas: {allowed}).")

    title_norm = normalize_text(raw_job.title)
    req_norm = normalize_text(" ".join(parsed_job.required_skills))
    desc_head_norm = normalize_text(raw_job.description[:1500])
    searchable = f"{title_norm} {req_norm} {desc_head_norm}"

    for keyword in preferences.excluded_keywords:
        kw_norm = normalize_text(keyword)
        if kw_norm and kw_norm in searchable:
            flags.append(f"Palavra-chave excluída detectada: '{keyword}'.")

    if (
        preferences.min_salary_monthly_brl is not None
        and parsed_job.salary_max is not None
        and (parsed_job.salary_currency or "").upper() == "BRL"
    ):
        monthly_max = parsed_job.salary_max
        if parsed_job.salary_period == "yearly":
            monthly_max = parsed_job.salary_max / 12.0
        if parsed_job.salary_period in {"monthly", "yearly", "unknown"}:
            if monthly_max < preferences.min_salary_monthly_brl:
                flags.append(
                    f"Salário máximo informado (R$ {monthly_max:,.2f}/mês) abaixo do mínimo "
                    f"desejado (R$ {preferences.min_salary_monthly_brl:,.2f}/mês)."
                )

    return flags


def compute_match_result(
    raw_job: RawJob,
    parsed_job: ParsedJob,
    dimensions: MatchDimensionScores,
    profile_config: ProfileConfig,
) -> MatchResult:
    """Calcula score ponderado (0–100) + penalidade e bloqueio por dealbreakers."""
    weights = profile_config.scoring.weights.normalized()
    raw_score = (
        dimensions.technical_stack_score * weights["technical_stack"]
        + dimensions.seniority_experience_score * weights["seniority_experience"]
        + dimensions.domain_responsibilities_score * weights["domain_responsibilities"]
        + dimensions.language_culture_mode_score * weights["language_culture_mode"]
    )
    raw_score = round(max(0.0, min(100.0, raw_score)), 2)

    flags = evaluate_dealbreakers(raw_job, parsed_job, profile_config.preferences)
    penalty = profile_config.scoring.dealbreaker_penalty if flags else 0.0
    blocked = bool(flags)
    final_score = round(max(0.0, min(100.0, raw_score - penalty)), 2)

    return MatchResult(
        dimensions=dimensions,
        weights_used=weights,
        raw_score=raw_score,
        dealbreaker_flags=flags,
        dealbreaker_penalty_applied=penalty,
        blocked_by_dealbreaker=blocked,
        final_score=final_score,
    )


def build_skipped_dealbreaker_result(
    flags: list[str],
    scoring_config: ScoringConfig,
) -> tuple[MatchResult, CareerAnalysis]:
    """Cria avaliação determinística quando dealbreaker_policy='skip_before_llm' dispara."""
    zero_dims = MatchDimensionScores(
        technical_stack_score=0.0,
        technical_stack_reason="Vaga descartada antes do Matcher por violação de dealbreaker.",
        seniority_experience_score=0.0,
        seniority_experience_reason="Vaga descartada antes do Matcher por violação de dealbreaker.",
        domain_responsibilities_score=0.0,
        domain_responsibilities_reason="Vaga descartada antes do Matcher por violação de dealbreaker.",
        language_culture_mode_score=0.0,
        language_culture_mode_reason="Vaga descartada antes do Matcher por violação de dealbreaker.",
    )
    match_result = MatchResult(
        dimensions=zero_dims,
        weights_used=scoring_config.weights.normalized(),
        raw_score=0.0,
        dealbreaker_flags=flags,
        dealbreaker_penalty_applied=scoring_config.dealbreaker_penalty,
        blocked_by_dealbreaker=True,
        final_score=0.0,
    )
    career_analysis = CareerAnalysis(
        recommendation="skip",
        should_apply=False,
        executive_summary="Vaga descartada automaticamente por violar regras rígidas (dealbreakers) do seu perfil.",
        strengths=[],
        gaps_and_risks=list(flags),
        mitigation_tips=[
            "Se desejar considerar este tipo de vaga no futuro, ajuste as preferências em config/profile.yaml."
        ],
        verdict_rationale="Bloqueio determinístico por dealbreaker com política skip_before_llm ativa.",
    )
    return match_result, career_analysis


def build_fast_discard_career_analysis(
    raw_job: RawJob,
    match_result: MatchResult,
    min_score: float,
) -> CareerAnalysis:
    """Gera parecer objetivo em PT-BR sem gastar LLM quando a vaga não passa no corte do Matcher."""
    dims = match_result.dimensions
    gaps: list[str] = list(match_result.dealbreaker_flags)
    if dims.missing_required_skills:
        gaps.append(
            "Requisitos obrigatórios faltantes: " + ", ".join(dims.missing_required_skills[:8])
        )
    if not gaps:
        gaps.append(
            f"Aderência geral ({match_result.final_score:.1f}/100) abaixo do corte configurado ({min_score:.0f})."
        )

    strengths: list[str] = []
    if dims.matched_skills:
        strengths.append("Skills compatíveis: " + ", ".join(dims.matched_skills[:8]))

    recommendation = "consider" if (not match_result.blocked_by_dealbreaker and match_result.final_score >= max(0.0, min_score - 12.0)) else "skip"
    return CareerAnalysis(
        recommendation=recommendation,  # type: ignore[arg-type]
        should_apply=False,
        executive_summary=(
            f"Descarte rápido após o Matcher: {raw_job.title} @ {raw_job.company} obteve "
            f"{match_result.final_score:.1f}/100 (corte mínimo: {min_score:.0f})."
        ),
        strengths=strengths,
        gaps_and_risks=gaps,
        mitigation_tips=[
            "Se ainda quiser avaliar esta vaga em profundidade, use o botão 'Gerar Pacote e PDF Agora' no Dashboard."
        ],
        verdict_rationale=(
            "Vaga descartada automaticamente após o Profile Matcher para economizar tempo e tokens "
            "por não atingir a aderência mínima configurada."
        ),
    )


def should_trigger_application_assistant(
    match_result: MatchResult,
    career_analysis: CareerAnalysis,
    scoring_config: ScoringConfig,
    force_pack: bool = False,
) -> bool:
    """Define se o agente Application Assistant deve ser acionado."""
    if force_pack:
        return True
    return (
        match_result.final_score >= scoring_config.min_score_to_apply
        and career_analysis.should_apply
        and not match_result.blocked_by_dealbreaker
    )
