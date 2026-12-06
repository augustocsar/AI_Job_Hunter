"""Testes unitários offline para mapeadores e coletores (Apify, Adzuna, Dry-Run)."""

from pathlib import Path

import httpx

from ai_job_hunter.collectors.adzuna import AdzunaCollector
from ai_job_hunter.collectors.apify_indeed import map_apify_indeed_item
from ai_job_hunter.collectors.apify_linkedin import build_linkedin_search_url, map_apify_linkedin_item
from ai_job_hunter.collectors.dry_run import DryRunCollector
from ai_job_hunter.models.profile import AdzunaQuery, AdzunaSourceConfig, ApifyLinkedInQuery


def test_apify_linkedin_url_and_item_mapping() -> None:
    url = build_linkedin_search_url(
        ApifyLinkedInQuery(keywords="Python AI", location="Brazil", remote_only=True),
        posted_within_days=7,
    )
    assert "f_WT=2" in url
    assert "f_TPR=r604800" in url

    raw = map_apify_linkedin_item(
        {
            "id": "li-42",
            "title": "Senior Python Engineer",
            "companyName": "Tech Corp",
            "location": "Brazil (Remote)",
            "descriptionText": "Build APIs and LLM agents with Python.",
            "link": "https://www.linkedin.com/jobs/view/42/?trk=abc",
            "salaryInfo": ["R$ 14.000", "R$ 18.000"],
        }
    )
    assert raw is not None
    assert raw.source == "apify_linkedin"
    assert raw.work_mode == "remote"
    assert raw.canonical_url == "https://www.linkedin.com/jobs/view/42"
    assert "14.000" in (raw.salary_raw or "")


def test_apify_indeed_item_mapping() -> None:
    raw = map_apify_indeed_item(
        {
            "id": "ind-77",
            "positionName": "AI Developer",
            "company": "DataFlow",
            "location": "São Paulo",
            "isRemote": True,
            "description": "Python, CrewAI, FastAPI.",
            "url": "https://br.indeed.com/viewjob?jk=77&utm_source=test",
        }
    )
    assert raw is not None
    assert raw.source == "apify_indeed"
    assert raw.work_mode == "remote"
    assert raw.canonical_url == "https://br.indeed.com/viewjob?jk=77"


def test_adzuna_collector_with_mock_http_transport() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert "api.adzuna.com/v1/api/jobs/br/search/1" in str(request.url)
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "id": "adz-100",
                        "title": "Python AI Engineer",
                        "company": {"display_name": "NuvemAI"},
                        "location": {"display_name": "Remoto, Brasil"},
                        "description": "Experiência com Python, FastAPI e LLMs.",
                        "redirect_url": "https://www.adzuna.com.br/details/100",
                        "salary_min": 12000,
                        "salary_max": 16000,
                        "created": "2026-12-05T10:00:00Z",
                    }
                ]
            },
        )

    mock_client = httpx.Client(transport=httpx.MockTransport(handler))
    cfg = AdzunaSourceConfig(
        enabled=True,
        country="br",
        max_items=5,
        queries=[AdzunaQuery(what="python ai")],
    )
    collector = AdzunaCollector(
        app_id="test_id",
        app_key="test_key",
        config=cfg,
        http_client=mock_client,
    )
    jobs = collector.collect(limit=1)
    assert len(jobs) == 1
    assert jobs[0].source == "adzuna"
    assert jobs[0].company == "NuvemAI"
    assert jobs[0].work_mode == "remote"


def test_dry_run_collector_loads_fixtures() -> None:
    fixture = Path(__file__).resolve().parents[1] / "fixtures" / "sample_jobs.json"
    jobs = DryRunCollector(fixture).collect()
    assert len(jobs) == 4
