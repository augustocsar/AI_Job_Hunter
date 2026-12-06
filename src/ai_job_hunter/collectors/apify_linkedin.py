"""Coletor de vagas do LinkedIn via Actors públicos do Apify (sem cookies/login)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from urllib.parse import urlencode

from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from ai_job_hunter.collectors.base import BaseCollector, CollectorError
from ai_job_hunter.collectors.normalizer import build_raw_job
from ai_job_hunter.models.job import RawJob
from ai_job_hunter.models.profile import ApifyLinkedInQuery, ApifyLinkedInSourceConfig


def build_linkedin_search_url(query: ApifyLinkedInQuery, posted_within_days: int) -> str:
    """Constrói URL pública de busca de vagas do LinkedIn (sem autenticação)."""
    params: dict[str, str] = {
        "keywords": query.keywords,
        "location": query.location,
    }
    if query.remote_only:
        params["f_WT"] = "2"
    if posted_within_days > 0:
        params["f_TPR"] = f"r{posted_within_days * 86400}"
    return f"https://www.linkedin.com/jobs/search/?{urlencode(params)}"


def map_apify_linkedin_item(item: dict[str, Any]) -> RawJob | None:
    """Mapeia defensivamente um registro JSON de Actor público de LinkedIn para RawJob."""
    title = (
        item.get("title")
        or item.get("jobTitle")
        or item.get("positionName")
        or ""
    )
    company = (
        item.get("companyName")
        or item.get("company")
        or (item.get("companyInfo") or {}).get("name")
        or ""
    )
    description = (
        item.get("descriptionText")
        or item.get("description")
        or item.get("jobDescription")
        or ""
    )
    if not title or not description:
        return None

    url = item.get("link") or item.get("jobUrl") or item.get("url")
    location = item.get("location") or item.get("jobLocation")
    salary = item.get("salary") or item.get("salaryInfo")
    if isinstance(salary, list):
        salary = " - ".join(str(x) for x in salary if x)
    elif salary is not None and not isinstance(salary, str):
        salary = str(salary)

    posted_at = item.get("postedAt") or item.get("publishedAt") or item.get("date")
    source_id = str(item.get("id") or item.get("jobId") or "") or None
    explicit_mode = item.get("workplaceType") or item.get("workType")

    return build_raw_job(
        source="apify_linkedin",
        source_id=source_id,
        title=str(title),
        company=str(company or "Unknown Company"),
        location=str(location) if location else None,
        salary_raw=salary,
        description=str(description),
        url=str(url) if url else None,
        posted_at=str(posted_at) if posted_at else None,
        raw_metadata={"actor_workplace_type": explicit_mode},
    )


class ApifyLinkedInCollector(BaseCollector):
    """Executa Actor público de LinkedIn Jobs no Apify sem cookies."""

    source_name = "apify_linkedin"

    def __init__(
        self,
        api_token: str | None,
        config: ApifyLinkedInSourceConfig,
        posted_within_days: int = 7,
    ) -> None:
        self.api_token = api_token
        self.config = config
        self.posted_within_days = posted_within_days

    @retry(
        reraise=True,
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        retry=retry_if_exception_type(Exception),
    )
    def _run_actor(self, run_input: dict[str, Any], max_items: int | None = None) -> list[dict[str, Any]]:
        from apify_client import ApifyClient

        client = ApifyClient(self.api_token)
        actor = client.actor(self.config.actor_id)
        try:
            run = actor.call(
                run_input=run_input,
                run_timeout=timedelta(seconds=self.config.timeout_secs),
                max_items=max_items,
            )
        except TypeError:
            run = actor.call(
                run_input=run_input,
                timeout_secs=self.config.timeout_secs,
            )
        dataset_id = getattr(run, "default_dataset_id", None) or (
            run.get("defaultDatasetId") if isinstance(run, dict) else None
        )
        if not dataset_id:
            return []
        dataset_client = client.dataset(dataset_id)
        return list(dataset_client.iterate_items())

    def collect(self, limit: int | None = None) -> list[RawJob]:
        if not self.api_token:
            raise CollectorError(
                "APIFY_API_TOKEN não configurado no .env para a fonte apify_linkedin."
            )
        if not self.config.queries:
            return []

        max_items = limit if limit is not None else self.config.max_items
        urls = [
            build_linkedin_search_url(q, self.posted_within_days)
            for q in self.config.queries
        ]
        run_input: dict[str, Any] = {
            "urls": urls,
            "count": max_items,
            "scrapeCompany": False,
        }
        try:
            items = self._run_actor(run_input, max_items=max_items)
        except Exception as exc:
            raise CollectorError(f"Falha ao executar Apify LinkedIn ({self.config.actor_id}): {exc}") from exc

        jobs: list[RawJob] = []
        for item in items:
            mapped = map_apify_linkedin_item(item)
            if mapped is not None:
                jobs.append(mapped)
            if len(jobs) >= max_items:
                break
        return jobs
