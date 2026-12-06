"""Coletor oficial da API REST do Adzuna como fonte independente."""

from __future__ import annotations

from typing import Any

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from ai_job_hunter.collectors.base import BaseCollector, CollectorError
from ai_job_hunter.collectors.normalizer import build_raw_job
from ai_job_hunter.models.job import RawJob
from ai_job_hunter.models.profile import AdzunaSourceConfig


def map_adzuna_item(item: dict[str, Any], country: str) -> RawJob | None:
    """Mapeia um item retornado pela API oficial do Adzuna para RawJob."""
    title = item.get("title") or ""
    company = (item.get("company") or {}).get("display_name") or ""
    description = item.get("description") or ""
    if not title or not description:
        return None

    location = (item.get("location") or {}).get("display_name")
    url = item.get("redirect_url")
    posted_at = item.get("created")
    source_id = str(item.get("id") or "") or None

    salary_min = item.get("salary_min")
    salary_max = item.get("salary_max")
    salary_raw: str | None = None
    if salary_min is not None or salary_max is not None:
        salary_raw = f"{salary_min or ''} - {salary_max or ''} ({country.upper()})".strip(" -")

    return build_raw_job(
        source="adzuna",
        source_id=source_id,
        title=str(title),
        company=str(company or "Unknown Company"),
        location=str(location) if location else None,
        salary_raw=salary_raw,
        description=str(description),
        url=str(url) if url else None,
        posted_at=str(posted_at) if posted_at else None,
        raw_metadata={
            "category": (item.get("category") or {}).get("label"),
            "contract_type": item.get("contract_type"),
            "contract_time": item.get("contract_time"),
            "salary_is_predicted": item.get("salary_is_predicted"),
        },
    )


class AdzunaCollector(BaseCollector):
    """Consulta a API oficial do Adzuna com paginação e retry."""

    source_name = "adzuna"

    def __init__(
        self,
        app_id: str | None,
        app_key: str | None,
        config: AdzunaSourceConfig,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.app_id = app_id
        self.app_key = app_key
        self.config = config
        self._http_client = http_client

    @retry(
        reraise=True,
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=8),
        retry=retry_if_exception_type((httpx.HTTPStatusError, httpx.TransportError)),
    )
    def _fetch_page(
        self,
        client: httpx.Client,
        country: str,
        page: int,
        params: dict[str, Any],
    ) -> dict[str, Any]:
        endpoint = f"https://api.adzuna.com/v1/api/jobs/{country.lower()}/search/{page}"
        response = client.get(endpoint, params=params, timeout=30.0)
        response.raise_for_status()
        return response.json()

    def collect(self, limit: int | None = None) -> list[RawJob]:
        if not self.app_id or not self.app_key:
            raise CollectorError(
                "ADZUNA_APP_ID e/ou ADZUNA_APP_KEY não configurados no .env para a fonte adzuna."
            )
        if not self.config.queries:
            return []

        max_items = limit if limit is not None else self.config.max_items
        jobs: list[RawJob] = []
        owns_client = self._http_client is None
        client = self._http_client or httpx.Client()

        try:
            for query in self.config.queries:
                page = 1
                while len(jobs) < max_items:
                    remaining = max_items - len(jobs)
                    params: dict[str, Any] = {
                        "app_id": self.app_id,
                        "app_key": self.app_key,
                        "results_per_page": min(50, remaining),
                        "what": query.what,
                        "max_days_old": self.config.max_days_old,
                        "content-type": "application/json",
                    }
                    if query.where:
                        params["where"] = query.where

                    try:
                        payload = self._fetch_page(client, self.config.country, page, params)
                    except Exception as exc:
                        raise CollectorError(f"Falha na API oficial do Adzuna: {exc}") from exc

                    results = payload.get("results") or []
                    if not results:
                        break

                    for item in results:
                        mapped = map_adzuna_item(item, self.config.country)
                        if mapped is not None:
                            jobs.append(mapped)
                        if len(jobs) >= max_items:
                            break
                    page += 1
        finally:
            if owns_client:
                client.close()

        return jobs
