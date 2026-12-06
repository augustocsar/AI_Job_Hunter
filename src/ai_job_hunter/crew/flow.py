"""Orquestração híbrida com CrewAI Flows, salvamento incremental e vaga avulsa."""

from __future__ import annotations

import json
import re
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Any

from crewai.flow.flow import Flow, listen, start
from pydantic import BaseModel, Field

from ai_job_hunter.collectors import CollectionReport, collect_jobs
from ai_job_hunter.collectors.normalizer import strip_accents
from ai_job_hunter.config import AppContext
from ai_job_hunter.crew.runner import AgentBackend, CrewAIAgentBackend, MockAgentBackend
from ai_job_hunter.models.application import ApplicationPackage
from ai_job_hunter.models.evaluation import (
    CareerAnalysis,
    JobEvaluation,
    JobIndexEntry,
    MatchResult,
)
from ai_job_hunter.models.job import ParsedJob, RawJob
from ai_job_hunter.models.profile import CandidateProfile
from ai_job_hunter.profile.extractor import load_candidate_profile
from ai_job_hunter.rendering.markdown_writer import (
    write_analysis_markdown,
    write_application_pack_markdown,
    write_run_summary_markdown,
    write_tailored_resume_markdown,
)
from ai_job_hunter.rendering.pdf_generator import generate_ats_resume_pdf
from ai_job_hunter.scoring.engine import (
    build_fast_discard_career_analysis,
    build_skipped_dealbreaker_result,
    compute_match_result,
    evaluate_dealbreakers,
    resolve_effective_work_mode,
    should_trigger_application_assistant,
)
from ai_job_hunter.storage.index_store import IndexStore, atomic_write_json

ProgressCallback = Callable[[str, int, int], None]


def slugify(text: str, max_len: int = 36) -> str:
    """Gera slug seguro para nomes de pastas no Windows."""
    clean = strip_accents(text).lower()
    clean = re.sub(r"[^a-z0-9]+", "_", clean).strip("_")
    return (clean[:max_len].strip("_")) or "item"


class ProcessedJobOutcome(BaseModel):
    """Resultado completo do processamento de uma única vaga."""

    raw_job: RawJob
    parsed_job: ParsedJob
    evaluation: JobEvaluation
    application_package: ApplicationPackage | None = None
    index_entry: JobIndexEntry
    output_dir: str
    pdf_path: str | None = None


class RunReport(BaseModel):
    """Resumo final de uma rodada completa do JobHunterFlow."""

    run_date: str
    summary_path: str | None = None
    total_raw_collected: int = 0
    duplicates_removed_in_batch: int = 0
    skipped_already_seen: int = 0
    processed_count: int = 0
    recommended_count: int = 0
    packages_generated_count: int = 0
    counts_by_source: dict[str, int] = Field(default_factory=dict)
    source_errors: dict[str, str] = Field(default_factory=dict)
    job_errors: dict[str, str] = Field(default_factory=dict)
    entries: list[JobIndexEntry] = Field(default_factory=list)


class JobHunterFlowState(BaseModel):
    """Estado interno gerenciado pelo CrewAI Flow."""

    run_date: str = Field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d"))
    collected_jobs: list[RawJob] = Field(default_factory=list)
    unseen_jobs: list[RawJob] = Field(default_factory=list)
    total_raw_collected: int = 0
    duplicates_removed_in_batch: int = 0
    skipped_already_seen: int = 0
    counts_by_source: dict[str, int] = Field(default_factory=dict)
    source_errors: dict[str, str] = Field(default_factory=dict)
    job_errors: dict[str, str] = Field(default_factory=dict)
    processed_entries: list[JobIndexEntry] = Field(default_factory=list)
    summary_path: str | None = None


def _persist_application_artifacts(
    *,
    ctx: AppContext,
    job_dir: Path,
    raw_job: RawJob,
    package: ApplicationPackage,
) -> Path:
    """Salva JSON, Markdowns e PDF ATS-friendly do pacote de candidatura."""
    atomic_write_json(job_dir / "application_pack.json", package.model_dump(mode="json"))
    write_application_pack_markdown(job_dir / "application_pack.md", raw_job, package)
    write_tailored_resume_markdown(job_dir / "tailored_resume.md", package)

    pdf_path = job_dir / "tailored_resume.pdf"
    template_path = ctx.templates_dir / "resume_ats.html"
    generate_ats_resume_pdf(
        tailored_resume=package.tailored_resume,
        output_pdf_path=pdf_path,
        template_path=template_path,
        language=package.output_language,
    )
    return pdf_path


def process_single_job(
    *,
    ctx: AppContext,
    raw_job: RawJob,
    profile: CandidateProfile,
    index_store: IndexStore,
    backend: AgentBackend,
    run_date: str | None = None,
    min_score_override: float | None = None,
    force_pack: bool = False,
) -> ProcessedJobOutcome:
    """Executa toda a pipeline (Parser -> Dealbreakers -> Matcher -> Analyst -> Assistant) para 1 vaga."""
    effective_date = run_date or datetime.now().strftime("%Y-%m-%d")
    scoring_cfg = ctx.profile_config.scoring
    if min_score_override is not None:
        scoring_cfg = scoring_cfg.model_copy(update={"min_score_to_apply": min_score_override})
    profile_cfg = ctx.profile_config.model_copy(update={"scoring": scoring_cfg})

    # Pré-filtro determinístico instantâneo (0 tokens) antes mesmo do Parser
    raw_only_flags = evaluate_dealbreakers(
        raw_job,
        ParsedJob(work_mode=raw_job.work_mode),
        profile_cfg.preferences,
    )
    if raw_only_flags and scoring_cfg.dealbreaker_policy == "skip_before_llm" and not force_pack:
        parsed_job = ParsedJob(
            detected_language="unknown",
            work_mode=raw_job.work_mode,
            summary_pt=f"Descartada instantaneamente antes da IA por dealbreaker: {raw_only_flags[0]}",
        )
        match_result, career_analysis = build_skipped_dealbreaker_result(raw_only_flags, scoring_cfg)
    else:
        parsed_job = backend.parse_job(raw_job)
        pre_flags = evaluate_dealbreakers(raw_job, parsed_job, profile_cfg.preferences)

        if pre_flags and scoring_cfg.dealbreaker_policy == "skip_before_llm" and not force_pack:
            match_result, career_analysis = build_skipped_dealbreaker_result(pre_flags, scoring_cfg)
        else:
            dimensions = backend.match_profile(raw_job, parsed_job, profile, profile_cfg.preferences)
            match_result = compute_match_result(raw_job, parsed_job, dimensions, profile_cfg)

            # Funil Fast-Fail: se não atingiu o corte mínimo ou tem dealbreaker, descarta na hora
            # sem gastar Career Analyst nem Application Assistant!
            if (
                match_result.blocked_by_dealbreaker
                or match_result.final_score < scoring_cfg.min_score_to_apply
            ) and not force_pack:
                career_analysis = build_fast_discard_career_analysis(
                    raw_job, match_result, scoring_cfg.min_score_to_apply
                )
            else:
                career_analysis = backend.analyze_career(raw_job, parsed_job, profile, match_result)
                if match_result.blocked_by_dealbreaker:
                    career_analysis = career_analysis.model_copy(
                        update={"should_apply": False, "recommendation": "skip"}
                    )

    evaluation = JobEvaluation(
        job_id=raw_job.job_id,
        match_result=match_result,
        career_analysis=career_analysis,
    )

    folder_name = f"{slugify(raw_job.company, 28)}_{slugify(raw_job.title, 34)}_{raw_job.job_id[:8]}"
    job_dir = ctx.outputs_dir / effective_date / folder_name
    job_dir.mkdir(parents=True, exist_ok=True)

    atomic_write_json(job_dir / "raw_job.json", raw_job.model_dump(mode="json"))
    atomic_write_json(job_dir / "parsed_job.json", parsed_job.model_dump(mode="json"))
    atomic_write_json(job_dir / "evaluation.json", evaluation.model_dump(mode="json"))
    write_analysis_markdown(job_dir / "analysis.md", raw_job, parsed_job, evaluation)

    package: ApplicationPackage | None = None
    pdf_path: Path | None = None
    if should_trigger_application_assistant(
        match_result, career_analysis, scoring_cfg, force_pack=force_pack
    ):
        package = backend.build_application_package(
            raw_job, parsed_job, profile, match_result, career_analysis
        )
        pdf_path = _persist_application_artifacts(
            ctx=ctx,
            job_dir=job_dir,
            raw_job=raw_job,
            package=package,
        )

    effective_mode = resolve_effective_work_mode(raw_job, parsed_job)
    merged_sources = [str(s) for s in raw_job.raw_metadata.get("merged_sources", [raw_job.source])]
    entry = JobIndexEntry(
        job_id=raw_job.job_id,
        dedup_key=raw_job.dedup_key,
        canonical_url=raw_job.canonical_url,
        url=raw_job.url,
        source=raw_job.source,
        merged_sources=merged_sources,
        title=raw_job.title,
        company=raw_job.company,
        location=raw_job.location,
        work_mode=effective_mode,
        detected_language=parsed_job.detected_language,
        final_score=match_result.final_score,
        recommendation=career_analysis.recommendation,
        should_apply=career_analysis.should_apply,
        dealbreaker_flags=match_result.dealbreaker_flags,
        run_date=effective_date,
        output_dir=str(job_dir),
        has_application_pack=package is not None,
        pdf_path=str(pdf_path) if pdf_path else None,
    )
    saved_entry = index_store.upsert(entry)

    return ProcessedJobOutcome(
        raw_job=raw_job,
        parsed_job=parsed_job,
        evaluation=evaluation,
        application_package=package,
        index_entry=saved_entry,
        output_dir=str(job_dir),
        pdf_path=str(pdf_path) if pdf_path else None,
    )


def generate_application_package_for_job(
    *,
    ctx: AppContext,
    job_id: str,
    profile: CandidateProfile,
    index_store: IndexStore,
    backend: AgentBackend,
) -> tuple[ApplicationPackage, Path]:
    """Gera pacote de candidatura + PDF sob demanda para uma vaga já analisada."""
    entry = index_store.get(job_id)
    if entry is None:
        raise KeyError(f"Vaga não encontrada no índice: {job_id}")

    job_dir = Path(entry.output_dir)
    raw_job = RawJob.model_validate(
        json.loads((job_dir / "raw_job.json").read_text(encoding="utf-8"))
    )
    parsed_job = ParsedJob.model_validate(
        json.loads((job_dir / "parsed_job.json").read_text(encoding="utf-8"))
    )
    evaluation = JobEvaluation.model_validate(
        json.loads((job_dir / "evaluation.json").read_text(encoding="utf-8"))
    )

    package = backend.build_application_package(
        raw_job,
        parsed_job,
        profile,
        evaluation.match_result,
        evaluation.career_analysis,
    )
    pdf_path = _persist_application_artifacts(
        ctx=ctx,
        job_dir=job_dir,
        raw_job=raw_job,
        package=package,
    )
    index_store.update_application_artifacts(job_id=job_id, pdf_path=str(pdf_path))
    return package, pdf_path


class JobHunterFlow(Flow[JobHunterFlowState]):
    """CrewAI Flow principal do AI_Job_Hunter."""

    def __init__(
        self,
        *,
        ctx: AppContext,
        profile: CandidateProfile,
        index_store: IndexStore,
        backend: AgentBackend,
        selected_sources: list[str] | None = None,
        limit_per_source: int | None = None,
        min_score_override: float | None = None,
        dry_run: bool = False,
        force: bool = False,
        fixture_path: Path | None = None,
        on_progress: ProgressCallback | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self.ctx = ctx
        self.profile = profile
        self.index_store = index_store
        self.backend = backend
        self.selected_sources = selected_sources
        self.limit_per_source = limit_per_source
        self.min_score_override = min_score_override
        self.dry_run = dry_run
        self.force = force
        self.fixture_path = fixture_path
        self.on_progress = on_progress

    def _emit_progress(self, message: str, current: int, total: int) -> None:
        if self.on_progress is not None:
            try:
                self.on_progress(message, current, total)
            except Exception:
                # Callback de UI nunca deve interromper o fluxo de coleta/análise
                pass

    @start()
    def collect_step(self) -> CollectionReport:
        self._emit_progress("Coletando vagas das fontes configuradas...", 0, 1)
        report = collect_jobs(
            ctx=self.ctx,
            selected_sources=self.selected_sources,
            limit_per_source=self.limit_per_source,
            dry_run=self.dry_run,
            fixture_path=self.fixture_path,
        )
        self.state.collected_jobs = report.jobs
        self.state.total_raw_collected = report.total_raw_collected
        self.state.duplicates_removed_in_batch = report.duplicates_removed_in_batch
        self.state.counts_by_source = dict(report.counts_by_source)
        self.state.source_errors = dict(report.source_errors)
        return report

    @listen(collect_step)
    def filter_seen_step(self) -> int:
        unseen, skipped = self.index_store.filter_unseen(
            self.state.collected_jobs, force=self.force
        )
        self.state.unseen_jobs = unseen
        self.state.skipped_already_seen = skipped
        return len(unseen)

    @listen(filter_seen_step)
    def process_jobs_step(self) -> int:
        total = len(self.state.unseen_jobs)
        if total == 0:
            return 0

        max_workers = min(3, total)
        completed = 0
        state_lock = threading.Lock()
        self._emit_progress(
            f"Analisando {total} vaga(s) em paralelo ({max_workers}x) com descarte rápido...",
            0,
            total,
        )

        def _worker(raw_job: RawJob) -> tuple[RawJob, ProcessedJobOutcome | None, str | None]:
            try:
                outcome = process_single_job(
                    ctx=self.ctx,
                    raw_job=raw_job,
                    profile=self.profile,
                    index_store=self.index_store,
                    backend=self.backend,
                    run_date=self.state.run_date,
                    min_score_override=self.min_score_override,
                )
                return raw_job, outcome, None
            except Exception as exc:
                return raw_job, None, str(exc)

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = [executor.submit(_worker, job) for job in self.state.unseen_jobs]
            for future in as_completed(futures):
                raw_job, outcome, err = future.result()
                with state_lock:
                    completed += 1
                    if outcome is not None:
                        self.state.processed_entries.append(outcome.index_entry)
                        status_tag = (
                            f"✅ {outcome.index_entry.final_score:.0f}/100"
                            if outcome.index_entry.has_application_pack
                            else f"⚡ descartada ({outcome.index_entry.final_score:.0f}/100)"
                        )
                        self._emit_progress(
                            f"[{completed}/{total}] {raw_job.title} @ {raw_job.company} -> {status_tag}",
                            completed,
                            total,
                        )
                    else:
                        self.state.job_errors[f"{raw_job.company} — {raw_job.title}"] = err or "Erro desconhecido"
                        self._emit_progress(
                            f"[{completed}/{total}] Erro em {raw_job.title} @ {raw_job.company}",
                            completed,
                            total,
                        )
        return len(self.state.processed_entries)

    @listen(process_jobs_step)
    def summary_step(self) -> RunReport:
        run_dir = self.ctx.outputs_dir / self.state.run_date
        run_dir.mkdir(parents=True, exist_ok=True)
        summary_file = run_dir / "summary.md"

        sorted_entries = sorted(
            self.state.processed_entries,
            key=lambda e: e.final_score,
            reverse=True,
        )
        write_run_summary_markdown(
            summary_path=summary_file,
            run_date=self.state.run_date,
            entries=sorted_entries,
            counts_by_source=self.state.counts_by_source,
            duplicates_removed=self.state.duplicates_removed_in_batch,
            skipped_already_seen=self.state.skipped_already_seen,
            source_errors=self.state.source_errors,
            job_errors=self.state.job_errors,
        )
        self.state.summary_path = str(summary_file)
        self._emit_progress("Rodada concluída!", 1, 1)

        return RunReport(
            run_date=self.state.run_date,
            summary_path=self.state.summary_path,
            total_raw_collected=self.state.total_raw_collected,
            duplicates_removed_in_batch=self.state.duplicates_removed_in_batch,
            skipped_already_seen=self.state.skipped_already_seen,
            processed_count=len(sorted_entries),
            recommended_count=sum(1 for e in sorted_entries if e.should_apply),
            packages_generated_count=sum(1 for e in sorted_entries if e.has_application_pack),
            counts_by_source=self.state.counts_by_source,
            source_errors=self.state.source_errors,
            job_errors=self.state.job_errors,
            entries=sorted_entries,
        )


def resolve_backend(ctx: AppContext, mock_llm: bool = False) -> AgentBackend:
    """Seleciona CrewAIAgentBackend ou MockAgentBackend."""
    if mock_llm:
        return MockAgentBackend()
    return CrewAIAgentBackend(ctx.env)


def run_job_hunter_flow(
    *,
    ctx: AppContext,
    selected_sources: list[str] | None = None,
    limit_per_source: int | None = None,
    min_score_override: float | None = None,
    dry_run: bool = False,
    force: bool = False,
    mock_llm: bool = False,
    resume_path_override: Path | None = None,
    fixture_path: Path | None = None,
    on_progress: ProgressCallback | None = None,
) -> RunReport:
    """Função fachada para rodar o JobHunterFlow a partir da CLI ou Streamlit."""
    resume_path = resume_path_override or ctx.resolve_resume_path()
    profile, _ = load_candidate_profile(
        resume_path=resume_path,
        cache_path=ctx.resume_cache_path,
        env=ctx.env,
        use_llm=not mock_llm,
    )
    index_store = IndexStore(ctx.index_path)
    backend = resolve_backend(ctx, mock_llm=mock_llm)

    flow = JobHunterFlow(
        ctx=ctx,
        profile=profile,
        index_store=index_store,
        backend=backend,
        selected_sources=selected_sources,
        limit_per_source=limit_per_source,
        min_score_override=min_score_override,
        dry_run=dry_run,
        force=force,
        fixture_path=fixture_path,
        on_progress=on_progress,
    )
    return flow.kickoff()
