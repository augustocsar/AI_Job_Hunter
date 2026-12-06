"""Adaptador para criação de RawJob a partir de vaga avulsa (CLI / Streamlit)."""

from __future__ import annotations

from ai_job_hunter.collectors.normalizer import build_raw_job
from ai_job_hunter.models.job import RawJob, WorkMode


def build_manual_job(
    *,
    title: str,
    company: str,
    description: str,
    url: str | None = None,
    location: str | None = None,
    work_mode: WorkMode | None = None,
    salary_raw: str | None = None,
) -> RawJob:
    """Normaliza uma vaga colada manualmente pelo usuário para o fluxo padrão."""
    return build_raw_job(
        source="manual",
        title=title,
        company=company,
        description=description,
        url=url,
        location=location,
        work_mode=work_mode,
        salary_raw=salary_raw,
        raw_metadata={"manual_entry": True},
    )
