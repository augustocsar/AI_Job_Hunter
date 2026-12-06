"""Orquestrador da camada de coleta plugável com isolamento de erro por fonte."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ai_job_hunter.collectors.adzuna import AdzunaCollector
from ai_job_hunter.collectors.apify_indeed import ApifyIndeedCollector
from ai_job_hunter.collectors.apify_linkedin import ApifyLinkedInCollector
from ai_job_hunter.collectors.base import BaseCollector, CollectorError
from ai_job_hunter.collectors.dry_run import DryRunCollector
from ai_job_hunter.collectors.manual import build_manual_job
from ai_job_hunter.collectors.normalizer import deduplicate_jobs
from ai_job_hunter.collectors.url_importer import ImportedJobDraft, fetch_job_from_url, parse_job_html
from ai_job_hunter.config import AppContext
from ai_job_hunter.models.job import RawJob


@dataclass
class CollectionReport:
    """Resumo da etapa de coleta multi-fonte."""

    jobs: list[RawJob] = field(default_factory=list)
    total_raw_collected: int = 0
    duplicates_removed_in_batch: int = 0
    counts_by_source: dict[str, int] = field(default_factory=dict)
    source_errors: dict[str, str] = field(default_factory=dict)


def build_enabled_collectors(
    ctx: AppContext,
    selected_sources: list[str] | None = None,
    dry_run: bool = False,
    fixture_path: Path | None = None,
) -> list[BaseCollector]:
    """Instancia apenas os coletores habilitados/solicitados."""
    if dry_run or (selected_sources and "dry_run" in selected_sources):
        path = fixture_path or (ctx.fixtures_dir / "sample_jobs.json")
        return [DryRunCollector(path)]

    wanted = set(selected_sources) if selected_sources else None
    sources_cfg = ctx.search_config.sources
    collectors: list[BaseCollector] = []

    if (wanted is None and sources_cfg.apify_linkedin.enabled) or (
        wanted is not None and "apify_linkedin" in wanted
    ):
        collectors.append(
            ApifyLinkedInCollector(
                api_token=ctx.env.apify_api_token,
                config=sources_cfg.apify_linkedin,
                posted_within_days=ctx.search_config.defaults.posted_within_days,
            )
        )

    if (wanted is None and sources_cfg.apify_indeed.enabled) or (
        wanted is not None and "apify_indeed" in wanted
    ):
        collectors.append(
            ApifyIndeedCollector(
                api_token=ctx.env.apify_api_token,
                config=sources_cfg.apify_indeed,
            )
        )

    if (wanted is None and sources_cfg.adzuna.enabled) or (
        wanted is not None and "adzuna" in wanted
    ):
        collectors.append(
            AdzunaCollector(
                app_id=ctx.env.adzuna_app_id,
                app_key=ctx.env.adzuna_app_key,
                config=sources_cfg.adzuna,
            )
        )

    return collectors


def collect_jobs(
    ctx: AppContext,
    selected_sources: list[str] | None = None,
    limit_per_source: int | None = None,
    dry_run: bool = False,
    fixture_path: Path | None = None,
) -> CollectionReport:
    """Executa todos os coletores com isolamento de falha por fonte e deduplicação cruzada."""
    collectors = build_enabled_collectors(
        ctx=ctx,
        selected_sources=selected_sources,
        dry_run=dry_run,
        fixture_path=fixture_path,
    )
    all_raw: list[RawJob] = []
    report = CollectionReport()

    for collector in collectors:
        try:
            collected = collector.collect(limit=limit_per_source)
            report.counts_by_source[collector.source_name] = len(collected)
            all_raw.extend(collected)
        except CollectorError as exc:
            report.source_errors[collector.source_name] = str(exc)
        except Exception as exc:
            report.source_errors[collector.source_name] = f"Erro inesperado: {exc}"

    report.total_raw_collected = len(all_raw)
    unique_jobs, removed = deduplicate_jobs(all_raw)
    report.jobs = unique_jobs
    report.duplicates_removed_in_batch = removed
    return report


__all__ = [
    "AdzunaCollector",
    "ApifyIndeedCollector",
    "ApifyLinkedInCollector",
    "BaseCollector",
    "CollectionReport",
    "CollectorError",
    "DryRunCollector",
    "ImportedJobDraft",
    "build_enabled_collectors",
    "build_manual_job",
    "collect_jobs",
    "deduplicate_jobs",
    "fetch_job_from_url",
    "parse_job_html",
]
