"""Persistência atômica do índice local de vagas (data/jobs_index.json)."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

from ai_job_hunter.models.evaluation import JobIndexEntry, JobStatus, RecommendationLevel
from ai_job_hunter.models.job import RawJob, utc_now_iso


def atomic_write_json(path: Path, payload: Any) -> None:
    """Escreve JSON em arquivo temporário e substitui atomicamente com UTF-8."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(f"{path.suffix}.tmp")
    content = json.dumps(payload, ensure_ascii=False, indent=2)
    tmp_path.write_text(content, encoding="utf-8")
    os.replace(tmp_path, path)


class IndexStore:
    """Gerencia o índice local de vagas para deduplicação, ranking e status."""

    def __init__(self, index_path: Path) -> None:
        self.index_path = index_path
        self._lock = threading.RLock()
        self._entries: dict[str, JobIndexEntry] = {}
        self.load()

    def load(self) -> None:
        """Carrega registros do arquivo JSON, se existir."""
        with self._lock:
            self._entries = {}
            if not self.index_path.exists():
                return
            raw = json.loads(self.index_path.read_text(encoding="utf-8"))
            items = raw.get("jobs", []) if isinstance(raw, dict) else raw
            for item in items:
                entry = JobIndexEntry.model_validate(item)
                self._entries[entry.job_id] = entry

    def save(self) -> None:
        """Persiste todos os registros de forma atômica."""
        with self._lock:
            payload = {
                "version": 1,
                "updated_at": utc_now_iso(),
                "jobs": [entry.model_dump(mode="json") for entry in self._entries.values()],
            }
            atomic_write_json(self.index_path, payload)

    def get(self, job_id: str) -> JobIndexEntry | None:
        """Busca uma vaga pelo job_id."""
        return self._entries.get(job_id)

    def has_seen(self, job: RawJob) -> bool:
        """Verifica se a vaga já foi indexada por job_id, canonical_url ou dedup_key."""
        if job.job_id in self._entries:
            return True
        for entry in self._entries.values():
            if job.canonical_url and entry.canonical_url and job.canonical_url == entry.canonical_url:
                return True
            if entry.dedup_key == job.dedup_key:
                return True
        return False

    def filter_unseen(self, jobs: list[RawJob], force: bool = False) -> tuple[list[RawJob], int]:
        """Filtra vagas que ainda não existem no índice. Retorna (novas, qtd_puladas)."""
        if force:
            return list(jobs), 0
        unseen: list[RawJob] = []
        skipped = 0
        for job in jobs:
            if self.has_seen(job):
                skipped += 1
            else:
                unseen.append(job)
        return unseen, skipped

    def upsert(self, entry: JobIndexEntry) -> JobIndexEntry:
        """Insere ou atualiza uma vaga preservando status/created_at anteriores e grava em disco."""
        with self._lock:
            existing = self._entries.get(entry.job_id)
            if existing is not None:
                entry = entry.model_copy(
                    update={
                        "created_at": existing.created_at,
                        "status": existing.status,
                        "updated_at": utc_now_iso(),
                    }
                )
            else:
                entry = entry.model_copy(update={"updated_at": utc_now_iso()})
            self._entries[entry.job_id] = entry
            self.save()
            return entry

    def update_status(self, job_id: str, status: JobStatus) -> JobIndexEntry:
        """Atualiza o status de candidatura de uma vaga existente."""
        entry = self._entries.get(job_id)
        if entry is None:
            raise KeyError(f"Vaga não encontrada no índice: {job_id}")
        updated = entry.model_copy(update={"status": status, "updated_at": utc_now_iso()})
        self._entries[job_id] = updated
        self.save()
        return updated

    def update_application_artifacts(
        self,
        job_id: str,
        pdf_path: str | None,
        has_application_pack: bool = True,
    ) -> JobIndexEntry:
        """Atualiza metadados do pacote de candidatura gerado sob demanda."""
        entry = self._entries.get(job_id)
        if entry is None:
            raise KeyError(f"Vaga não encontrada no índice: {job_id}")
        updated = entry.model_copy(
            update={
                "has_application_pack": has_application_pack,
                "pdf_path": pdf_path,
                "updated_at": utc_now_iso(),
            }
        )
        self._entries[job_id] = updated
        self.save()
        return updated

    def list_jobs(
        self,
        min_score: float = 0.0,
        sources: list[str] | None = None,
        work_modes: list[str] | None = None,
        recommendations: list[RecommendationLevel] | None = None,
        statuses: list[JobStatus] | None = None,
        query: str | None = None,
        limit: int | None = None,
    ) -> list[JobIndexEntry]:
        """Lista vagas filtradas e ordenadas por final_score descendente."""
        results: list[JobIndexEntry] = []
        q_lower = query.strip().lower() if query else None

        for entry in self._entries.values():
            if entry.final_score < min_score:
                continue
            if sources and entry.source not in sources:
                continue
            if work_modes and entry.work_mode not in work_modes:
                continue
            if recommendations and entry.recommendation not in recommendations:
                continue
            if statuses and entry.status not in statuses:
                continue
            if q_lower:
                haystack = f"{entry.title} {entry.company} {entry.location or ''}".lower()
                if q_lower not in haystack:
                    continue
            results.append(entry)

        results.sort(key=lambda item: (item.final_score, item.updated_at), reverse=True)
        if limit is not None and limit > 0:
            return results[:limit]
        return results

    def all_entries(self) -> list[JobIndexEntry]:
        """Retorna todas as entradas indexadas ordenadas por score descendente."""
        return self.list_jobs()
