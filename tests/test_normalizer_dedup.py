"""Testes unitários offline para normalização e deduplicação cruzada."""

from ai_job_hunter.collectors.normalizer import (
    build_raw_job,
    canonicalize_url,
    deduplicate_jobs,
    normalize_company,
)


def test_canonicalize_url_strips_tracking_params() -> None:
    url_a = "https://www.linkedin.com/jobs/view/12345/?utm_source=linkedin&trk=public&foo=bar"
    url_b = "https://www.linkedin.com/jobs/view/12345?foo=bar&refId=xyz999"
    assert canonicalize_url(url_a) == "https://www.linkedin.com/jobs/view/12345?foo=bar"
    assert canonicalize_url(url_a) == canonicalize_url(url_b)


def test_normalize_company_removes_corporate_suffixes() -> None:
    assert normalize_company("AetherTech Labs Inc.") == "aethertech labs"
    assert normalize_company("NuvemPay Pagamentos Ltda") == "nuvempay pagamentos"
    assert normalize_company("Banco Tradicional S.A.") == "banco tradicional"


def test_cross_source_deduplication_keeps_longest_description_and_merges_sources() -> None:
    linkedin_job = build_raw_job(
        source="apify_linkedin",
        title="Senior AI Engineer",
        company="AetherTech Labs Inc.",
        location="Remote - Brazil",
        work_mode="remote",
        url="https://www.linkedin.com/jobs/view/999/?utm_campaign=abc",
        description="Complete detailed description with Python, CrewAI, FastAPI, Docker, AWS and RAG.",
    )
    adzuna_job = build_raw_job(
        source="adzuna",
        title="Senior AI Engineer",
        company="AetherTech Labs",
        location="Remote",
        work_mode="remote",
        salary_raw="USD 6,000",
        url="https://www.adzuna.com/land/ad/123",
        description="Short snippet.",
    )
    unique_job = build_raw_job(
        source="apify_indeed",
        title="Backend Python Developer",
        company="Outra Empresa Ltda",
        location="Remote",
        work_mode="remote",
        description="Python backend role with FastAPI and PostgreSQL.",
    )

    deduped, removed = deduplicate_jobs([linkedin_job, adzuna_job, unique_job])

    assert removed == 1
    assert len(deduped) == 2

    merged = deduped[0]
    assert "Complete detailed description" in merged.description
    assert merged.salary_raw == "USD 6,000"
    assert set(merged.raw_metadata["merged_sources"]) == {"apify_linkedin", "adzuna"}
