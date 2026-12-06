"""Coletor de vagas do Indeed via Actors públicos do Apify."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from ai_job_hunter.collectors.base import BaseCollector, CollectorError
from ai_job_hunter.collectors.normalizer import build_raw_job
from ai_job_hunter.models.job import RawJob
from ai_job_hunter.models.profile import ApifyIndeedSourceConfig


def map_apify_indeed_item(item: dict[str, Any]) -> RawJob | None:
    """Mapeia defensivamente um item JSON de Actor público de Indeed para RawJob."""
    title = item.get("positionName") or item.get("title") or item.get("jobTitle") or ""
    company = item.get("company") or item.get("companyName") or ""
    description = item.get("description") or item.get("descriptionText") or ""
    if not title or not description:
        return None

    url = item.get("url") or item.get("externalApplyLink") or item.get("jobUrl")
    location = item.get("location")
    salary = item.get("salary")
    posted_at = item.get("postedAt") or item.get("postingDateParsed")
    source_id = str(item.get("id") or "") or None
    is_remote = item.get("isRemote") if isinstance(item.get("isRemote"), bool) else None

    return build_raw_job(
        source="apify_indeed",
        source_id=source_id,
        title=str(title),
        company=str(company or "Unknown Company"),
        location=str(location) if location else None,
        salary_raw=str(salary) if salary else None,
        description=str(description),
        url=str(url) if url else None,
        posted_at=str(posted_at) if posted_at else None,
        is_remote=is_remote,
        raw_metadata={"job_type": item.get("jobType")},
    )


class ApifyIndeedCollector(BaseCollector):
    """Executa Actor público de Indeed no Apify."""

    source_name = "apify_indeed"

    def __init__(
        self,
        api_token: str | None,
        config: ApifyIndeedSourceConfig,
    ) -> None:
        self.api_token = api_token
        self.config = config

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
                "APIFY_API_TOKEN não configurado no .env para a fonte apify_indeed."
            )
        if not self.config.queries:
            return []

        max_items = limit if limit is not None else self.config.max_items
        jobs: list[RawJob] = []
        per_query_limit = max(1, max_items // len(self.config.queries))

        for query in self.config.queries:
            run_input: dict[str, Any] = {
                "position": query.keywords,
                "country": query.country,
                "location": query.location,
                "maxItems": per_query_limit,
                "parseCompanyDetails": False,
                "saveOnlyUniqueItems": True,
            }
            try:
                items = self._run_actor(run_input, max_items=per_query_limit)
            except Exception as exc:
                raise CollectorError(
                    f"Falha ao executar Apify Indeed ({self.config.actor_id}): {exc}"
                ) from exc

            for item in items:
                mapped = map_apify_indeed_item(item)
                if mapped is not None:
                    jobs.append(mapped)
                if len(jobs) >= max_items:
                    return jobs
        return jobs
