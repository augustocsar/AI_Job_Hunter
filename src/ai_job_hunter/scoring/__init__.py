"""Motor determinístico de scoring e regras de dealbreakers."""

from ai_job_hunter.scoring.engine import (
    build_fast_discard_career_analysis,
    build_skipped_dealbreaker_result,
    compute_match_result,
    evaluate_dealbreakers,
    resolve_effective_work_mode,
    should_trigger_application_assistant,
)

__all__ = [
    "build_fast_discard_career_analysis",
    "build_skipped_dealbreaker_result",
    "compute_match_result",
    "evaluate_dealbreakers",
    "resolve_effective_work_mode",
    "should_trigger_application_assistant",
]
