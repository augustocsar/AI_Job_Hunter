"""Teste de integração ponta a ponta 100% offline (Dry-Run + MockAgentBackend)."""

from pathlib import Path

from ai_job_hunter.config import AppContext
from ai_job_hunter.crew.flow import (
    generate_application_package_for_job,
    resolve_backend,
    run_job_hunter_flow,
)
from ai_job_hunter.profile.extractor import load_candidate_profile
from ai_job_hunter.storage.index_store import IndexStore


def test_full_flow_dry_run_offline_dedup_dealbreaker_and_pdf(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[1]

    # Cria currículo temporário em Markdown
    sample_cv = tmp_path / "curriculo.md"
    sample_cv.write_text(
        "# Augusto Silva\n"
        "Senior Python & AI Engineer\n"
        "Email: augusto@example.com | github.com/augusto\n\n"
        "Skills: Python, FastAPI, Pydantic, CrewAI, LangGraph, RAG, Docker, PostgreSQL, AWS, pytest, Streamlit.\n",
        encoding="utf-8",
    )

    ctx = AppContext(root_dir=repo_root, fallback_to_example=True)
    ctx.data_dir = tmp_path / "data"
    ctx.outputs_dir = tmp_path / "outputs"
    ctx.index_path = ctx.data_dir / "jobs_index.json"
    ctx.resume_cache_path = ctx.data_dir / "resume_cache.json"

    report = run_job_hunter_flow(
        ctx=ctx,
        dry_run=True,
        mock_llm=True,
        resume_path_override=sample_cv,
    )

    # fixtures/sample_jobs.json tem 4 vagas, sendo 1 duplicata cruzada (LinkedIn + Adzuna)
    assert report.total_raw_collected == 4
    assert report.duplicates_removed_in_batch == 1
    assert report.processed_count == 3
    assert report.summary_path is not None
    assert Path(report.summary_path).exists()

    # Verifica que o dealbreaker presencial foi bloqueado e não gerou pacote
    onsite_entries = [e for e in report.entries if e.work_mode == "onsite"]
    assert len(onsite_entries) == 1
    assert onsite_entries[0].has_application_pack is False
    assert onsite_entries[0].recommendation == "skip"
    assert len(onsite_entries[0].dealbreaker_flags) >= 1

    # Verifica que vagas compatíveis acima de 70 geraram pacote + PDF ATS
    with_pack = [e for e in report.entries if e.has_application_pack]
    assert len(with_pack) >= 1
    for entry in with_pack:
        assert entry.pdf_path is not None
        assert Path(entry.pdf_path).exists()
        assert (Path(entry.output_dir) / "analysis.md").exists()
        assert (Path(entry.output_dir) / "application_pack.md").exists()
        assert (Path(entry.output_dir) / "tailored_resume.md").exists()

    # Segunda execução sem --force deve pular todas as 3 vagas já vistas
    report_second = run_job_hunter_flow(
        ctx=ctx,
        dry_run=True,
        mock_llm=True,
        resume_path_override=sample_cv,
    )
    assert report_second.skipped_already_seen == 3
    assert report_second.processed_count == 0

    # Testa geração sob demanda do pacote para a vaga que ficou sem pacote
    store = IndexStore(ctx.index_path)
    profile, cache_hit = load_candidate_profile(
        resume_path=sample_cv,
        cache_path=ctx.resume_cache_path,
        use_llm=False,
    )
    assert cache_hit is True

    _, generated_pdf = generate_application_package_for_job(
        ctx=ctx,
        job_id=onsite_entries[0].job_id,
        profile=profile,
        index_store=store,
        backend=resolve_backend(ctx, mock_llm=True),
    )
    assert generated_pdf.exists()
    assert store.get(onsite_entries[0].job_id).has_application_pack is True  # type: ignore[union-attr]
