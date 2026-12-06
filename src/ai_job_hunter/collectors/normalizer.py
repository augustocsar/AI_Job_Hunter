"""Normalização de vagas para RawJob e deduplicação cruzada entre fontes."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from ai_job_hunter.models.job import JobSource, RawJob, WorkMode

TRACKING_QUERY_PREFIXES = ("utm_", "trk", "ref", "tracking", "fbclid", "gclid", "mc_")
TRACKING_QUERY_EXACT = {
    "refid",
    "trackingid",
    "ebp",
    "position",
    "pagenum",
    "currentjobid",
    "alternatechannel",
    "vjk",
    "from",
    "advn",
}

COMPANY_SUFFIX_PATTERN = re.compile(
    r"(?<!\w)(?:s\.a\.?|s/a|ltda\.?|sa|inc\.?|llc|corp\.?|corporation|ltd\.?|limited|gmbh|eireli|me|epp)(?!\w)",
    flags=re.IGNORECASE,
)


def strip_accents(text: str) -> str:
    """Remove acentos mantendo caracteres ASCII legíveis."""
    normalized = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in normalized if not unicodedata.combining(ch))


def normalize_text(text: str | None) -> str:
    """Normaliza string para comparação semântica (lowercase, sem acentos/pontuação extra)."""
    if not text:
        return ""
    cleaned = strip_accents(text).lower()
    cleaned = re.sub(r"[^a-z0-9\s]", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def normalize_company(company: str | None) -> str:
    """Normaliza nome da empresa removendo sufixos societários comuns."""
    if not company:
        return "unknown"
    cleaned = strip_accents(company).lower()
    cleaned = COMPANY_SUFFIX_PATTERN.sub(" ", cleaned)
    cleaned = re.sub(r"[^a-z0-9\s]", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned or "unknown"


def canonicalize_url(url: str | None) -> str | None:
    """Remove query params de rastreamento e normaliza host/caminho da URL."""
    if not url or not url.strip():
        return None
    raw = url.strip()
    parsed = urlparse(raw)
    if not parsed.scheme or not parsed.netloc:
        return raw

    filtered_params: list[tuple[str, str]] = []
    for key, val in parse_qsl(parsed.query, keep_blank_values=False):
        lower_key = key.lower()
        if lower_key in TRACKING_QUERY_EXACT:
            continue
        if any(lower_key.startswith(prefix) for prefix in TRACKING_QUERY_PREFIXES):
            continue
        filtered_params.append((key, val))

    filtered_params.sort()
    clean_query = urlencode(filtered_params)
    clean_path = parsed.path.rstrip("/") or "/"
    return urlunparse(
        (
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            clean_path,
            "",
            clean_query,
            "",
        )
    )


def infer_work_mode(
    explicit: str | None = None,
    location: str | None = None,
    title: str | None = None,
    description: str | None = None,
    is_remote: bool | None = None,
) -> WorkMode:
    """Infere modalidade de trabalho de forma determinística a partir de metadados."""
    if is_remote is True:
        return "remote"

    candidates = [explicit or "", location or "", title or ""]
    combined = normalize_text(" ".join(candidates))
    if any(tok in combined for tok in ("hybrid", "hibrido", "hibrida")):
        return "hybrid"
    if any(tok in combined for tok in ("remote", "remoto", "remota", "home office", "anywhere")):
        return "remote"
    if any(tok in combined for tok in ("onsite", "on site", "presencial", "in office")):
        return "onsite"

    if description:
        desc_norm = normalize_text(description[:1200])
        if "presencial obrigatorio" in desc_norm or "100 presencial" in desc_norm:
            return "onsite"
        if "modelo hibrido" in desc_norm or "trabalho hibrido" in desc_norm:
            return "hybrid"
        if "100 remoto" in desc_norm or "fully remote" in desc_norm:
            return "remote"
    return "unknown"


def compute_dedup_key(
    company: str,
    title: str,
    location: str | None = None,
    work_mode: WorkMode = "unknown",
) -> str:
    """Gera chave determinística para deduplicação cruzada entre plataformas."""
    comp_norm = normalize_company(company)
    title_norm = normalize_text(title)
    if work_mode == "remote":
        loc_bucket = "remote"
    else:
        loc_norm = normalize_text(location)
        loc_bucket = loc_norm.split(" ")[0] if loc_norm else "unknown"
    signature = f"{comp_norm}|{title_norm}|{loc_bucket}"
    return hashlib.sha256(signature.encode("utf-8")).hexdigest()[:24]


def compute_job_id(canonical_url: str | None, dedup_key: str) -> str:
    """Gera job_id estável baseado em dedup_key (e URL canônica como fallback)."""
    seed = dedup_key or canonical_url or "unknown"
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:16]


def build_raw_job(
    *,
    source: JobSource,
    title: str,
    company: str,
    description: str,
    url: str | None = None,
    location: str | None = None,
    work_mode: WorkMode | None = None,
    salary_raw: str | None = None,
    posted_at: str | None = None,
    source_id: str | None = None,
    is_remote: bool | None = None,
    raw_metadata: dict[str, Any] | None = None,
) -> RawJob:
    """Constrói um RawJob normalizado pronto para deduplicação."""
    clean_title = (title or "Untitled Role").strip()
    clean_company = (company or "Unknown Company").strip()
    clean_desc = (description or "").strip()
    resolved_mode = work_mode or infer_work_mode(
        location=location,
        title=clean_title,
        description=clean_desc,
        is_remote=is_remote,
    )
    canon_url = canonicalize_url(url)
    dedup_key = compute_dedup_key(
        company=clean_company,
        title=clean_title,
        location=location,
        work_mode=resolved_mode,
    )
    job_id = compute_job_id(canon_url, dedup_key)
    meta = dict(raw_metadata or {})
    meta.setdefault("merged_sources", [source])
    return RawJob(
        job_id=job_id,
        dedup_key=dedup_key,
        source=source,
        source_id=source_id,
        title=clean_title,
        company=clean_company,
        location=location.strip() if location else None,
        work_mode=resolved_mode,
        salary_raw=salary_raw.strip() if salary_raw else None,
        description=clean_desc,
        url=url.strip() if url else None,
        canonical_url=canon_url,
        posted_at=posted_at,
        raw_metadata=meta,
    )


def deduplicate_jobs(jobs: list[RawJob]) -> tuple[list[RawJob], int]:
    """Deduplica vagas dentro de um lote (inclusive entre fontes distintas).

    Critérios:
    1. Igualdade de canonical_url (quando disponível)
    2. Igualdade de dedup_key (empresa + título + bucket de localização)

    Em caso de colisão, preserva a vaga com descrição mais completa e agrega
    as fontes em raw_metadata['merged_sources'].
    """
    unique: list[RawJob] = []
    by_url: dict[str, int] = {}
    by_dedup: dict[str, int] = {}
    duplicates_removed = 0

    for job in jobs:
        existing_idx: int | None = None
        if job.canonical_url and job.canonical_url in by_url:
            existing_idx = by_url[job.canonical_url]
        elif job.dedup_key in by_dedup:
            existing_idx = by_dedup[job.dedup_key]

        if existing_idx is None:
            idx = len(unique)
            meta = dict(job.raw_metadata)
            merged = list(dict.fromkeys([*meta.get("merged_sources", []), job.source]))
            meta["merged_sources"] = merged
            stored = job.model_copy(update={"raw_metadata": meta})
            unique.append(stored)
            if stored.canonical_url:
                by_url[stored.canonical_url] = idx
            by_dedup[stored.dedup_key] = idx
            continue

        duplicates_removed += 1
        current = unique[existing_idx]
        merged_sources = list(
            dict.fromkeys(
                [
                    *current.raw_metadata.get("merged_sources", [current.source]),
                    *job.raw_metadata.get("merged_sources", [job.source]),
                    current.source,
                    job.source,
                ]
            )
        )
        winner = job if len(job.description) > len(current.description) else current
        loser = current if winner is job else job

        updated_meta = dict(winner.raw_metadata)
        updated_meta["merged_sources"] = merged_sources
        winner = winner.model_copy(
            update={
                "salary_raw": winner.salary_raw or loser.salary_raw,
                "url": winner.url or loser.url,
                "canonical_url": winner.canonical_url or loser.canonical_url,
                "posted_at": winner.posted_at or loser.posted_at,
                "raw_metadata": updated_meta,
            }
        )
        unique[existing_idx] = winner
        if winner.canonical_url:
            by_url[winner.canonical_url] = existing_idx
        by_dedup[winner.dedup_key] = existing_idx

    return unique, duplicates_removed
