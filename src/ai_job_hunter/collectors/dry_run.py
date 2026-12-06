"""Coletor local para modo --dry-run usando fixtures JSON."""

from __future__ import annotations

import json
from pathlib import Path

from ai_job_hunter.collectors.base import BaseCollector, CollectorError
from ai_job_hunter.collectors.normalizer import build_raw_job
from ai_job_hunter.models.job import JobSource, RawJob


class DryRunCollector(BaseCollector):
    """Lê vagas de fixtures/sample_jobs.json sem fazer chamadas externas."""

    source_name = "dry_run"

    def __init__(self, fixture_path: Path) -> None:
        self.fixture_path = fixture_path

    def collect(self, limit: int | None = None) -> list[RawJob]:
        if not self.fixture_path.exists():
            raise CollectorError(f"Arquivo de fixture não encontrado: {self.fixture_path}")

        data = json.loads(self.fixture_path.read_text(encoding="utf-8"))
        items = data.get("jobs", data) if isinstance(data, dict) else data
        jobs: list[RawJob] = []

        for item in items:
            source: JobSource = item.get("source", "dry_run")
            job = build_raw_job(
                source=source,
                source_id=item.get("source_id"),
                title=item["title"],
                company=item["company"],
                location=item.get("location"),
                work_mode=item.get("work_mode"),
                salary_raw=item.get("salary_raw"),
                description=item["description"],
                url=item.get("url"),
                posted_at=item.get("posted_at"),
                raw_metadata=item.get("raw_metadata") or {},
            )
            jobs.append(job)
            if limit is not None and len(jobs) >= limit:
                break

        return jobs
