"""Testes unitários offline para IndexStore (escrita atômica, deduplicação e status)."""

from pathlib import Path

from ai_job_hunter.collectors.normalizer import build_raw_job
from ai_job_hunter.models.evaluation import JobIndexEntry
from ai_job_hunter.storage.index_store import IndexStore


def test_index_store_atomic_upsert_preserves_status_and_filters_seen(tmp_path: Path) -> None:
    index_file = tmp_path / "jobs_index.json"
    store = IndexStore(index_file)

    raw = build_raw_job(
        source="apify_linkedin",
        title="AI Engineer",
        company="Acme Corp",
        work_mode="remote",
        url="https://linkedin.com/jobs/view/123",
        description="Python + CrewAI",
    )

    entry = JobIndexEntry(
        job_id=raw.job_id,
        dedup_key=raw.dedup_key,
        canonical_url=raw.canonical_url,
        url=raw.url,
        source=raw.source,
        merged_sources=["apify_linkedin"],
        title=raw.title,
        company=raw.company,
        work_mode=raw.work_mode,
        detected_language="en",
        final_score=84.5,
        recommendation="strong_apply",
        should_apply=True,
        run_date="2026-12-06",
        output_dir=str(tmp_path / "out"),
        has_application_pack=True,
    )
    store.upsert(entry)
    assert index_file.exists()

    store.update_status(raw.job_id, "aplicada")
    reloaded = IndexStore(index_file)
    assert reloaded.get(raw.job_id) is not None
    assert reloaded.get(raw.job_id).status == "aplicada"  # type: ignore[union-attr]

    # Re-upsert deve preservar status 'aplicada'
    reloaded.upsert(entry.model_copy(update={"final_score": 88.0}))
    assert reloaded.get(raw.job_id).status == "aplicada"  # type: ignore[union-attr]
    assert reloaded.get(raw.job_id).final_score == 88.0  # type: ignore[union-attr]

    # Deduplicação contra o índice deve pular a vaga já vista
    unseen, skipped = reloaded.filter_unseen([raw], force=False)
    assert unseen == []
    assert skipped == 1

    # force=True permite reprocessar
    forced, skipped_forced = reloaded.filter_unseen([raw], force=True)
    assert len(forced) == 1
    assert skipped_forced == 0
