"""Importação de dados públicos de uma vaga a partir da URL (JSON-LD, HTML e fallback SPA)."""

from __future__ import annotations

import html as html_lib
import json
import re
from urllib.parse import unquote, urlparse

import httpx
from pydantic import BaseModel

from ai_job_hunter.collectors.normalizer import infer_work_mode
from ai_job_hunter.models.job import WorkMode

LD_JSON_RE = re.compile(
    r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    flags=re.IGNORECASE | re.DOTALL,
)
META_TAG_RE = re.compile(r"<meta\b[^>]*>", flags=re.IGNORECASE)
ATTR_RE = re.compile(r'([a-zA-Z_:][-a-zA-Z0-9_:.]*)\s*=\s*["\']([^"\']*)["\']')
TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", flags=re.IGNORECASE | re.DOTALL)
BLOCK_BREAK_RE = re.compile(r"</?(?:p|div|br|li|h[1-6]|tr|section|article)\b[^>]*>", flags=re.IGNORECASE)
NOISE_BLOCK_RE = re.compile(
    r"<(?:script|style|noscript|svg|nav|footer|header)\b[^>]*>.*?</(?:script|style|noscript|svg|nav|footer|header)>",
    flags=re.IGNORECASE | re.DOTALL,
)
TAG_RE = re.compile(r"<[^>]+>")

JS_ONLY_MARKERS = (
    "this website need javascript",
    "you need to enable javascript",
    "enable javascript to run this app",
    "please enable javascript",
    "checking your browser",
    "verify you are human",
)


class ImportedJobDraft(BaseModel):
    """Rascunho preenchido automaticamente a partir de uma URL de vaga."""

    url: str
    title: str = ""
    company: str = ""
    location: str = ""
    work_mode: WorkMode = "unknown"
    description: str = ""
    partial: bool = False
    warning: str | None = None
    extraction_method: str = "html"


def _html_to_clean_text(raw_html: str) -> str:
    cleaned = NOISE_BLOCK_RE.sub("\n", raw_html)
    cleaned = BLOCK_BREAK_RE.sub("\n", cleaned)
    cleaned = TAG_RE.sub(" ", cleaned)
    cleaned = html_lib.unescape(cleaned)
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in cleaned.splitlines()]
    non_empty = [ln for ln in lines if ln]
    return "\n".join(non_empty)


def _extract_meta_map(raw_html: str) -> dict[str, str]:
    metas: dict[str, str] = {}
    for tag in META_TAG_RE.findall(raw_html):
        attrs = {k.lower(): html_lib.unescape(v.strip()) for k, v in ATTR_RE.findall(tag)}
        key = (attrs.get("property") or attrs.get("name") or "").lower()
        val = attrs.get("content") or ""
        if key and val and key not in metas:
            metas[key] = val
    return metas


def _find_job_posting_ld(raw_html: str) -> dict | None:
    def _walk(obj: object) -> dict | None:
        if isinstance(obj, dict):
            obj_type = obj.get("@type")
            if obj_type == "JobPosting" or (
                isinstance(obj_type, list) and "JobPosting" in obj_type
            ):
                return obj
            for val in obj.values():
                found = _walk(val)
                if found:
                    return found
        elif isinstance(obj, list):
            for item in obj:
                found = _walk(item)
                if found:
                    return found
        return None

    for block in LD_JSON_RE.findall(raw_html):
        text = html_lib.unescape(block).strip()
        if not text:
            continue
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            continue
        found = _walk(data)
        if found:
            return found
    return None


def _extract_location_from_ld(posting: dict) -> str:
    loc = posting.get("jobLocation")
    if isinstance(loc, list) and loc:
        loc = loc[0]
    if isinstance(loc, dict):
        addr = loc.get("address")
        if isinstance(addr, dict):
            parts = [
                str(addr.get(k)).strip()
                for k in ("addressLocality", "addressRegion", "addressCountry")
                if addr.get(k)
            ]
            return ", ".join(dict.fromkeys(parts))
        if isinstance(addr, str):
            return addr.strip()
        if loc.get("name"):
            return str(loc["name"]).strip()
    if isinstance(loc, str):
        return loc.strip()
    return ""


def _guess_title_from_url(url: str) -> str:
    path = unquote(urlparse(url).path).strip("/")
    if not path:
        return ""
    segments = [s for s in path.split("/") if s]
    # Escolhe o último segmento que não seja apenas UUID/número
    for seg in reversed(segments):
        if re.fullmatch(r"[0-9a-fA-F-]{8,}|[0-9]+", seg):
            continue
        if seg.lower() in {"vagas", "jobs", "job", "view", "apply", "details", "careers"}:
            continue
        words = re.sub(r"[-_]+", " ", seg).strip()
        if len(words) >= 3:
            return words.title()
    return ""


def _guess_company_from_url(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    if not host:
        return ""
    parts = host.split(".")
    # Subdomínio dedicado (ex.: mjv.inhire.app, empresa.gupy.io)
    if len(parts) >= 3 and parts[0] not in {"www", "jobs", "careers", "br", "app"}:
        return parts[0].replace("-", " ").upper() if len(parts[0]) <= 4 else parts[0].replace("-", " ").title()
    return ""


def parse_job_html(url: str, raw_html: str) -> ImportedJobDraft:
    """Extrai rascunho de vaga a partir do HTML público (JSON-LD -> HTML -> fallback parcial)."""
    metas = _extract_meta_map(raw_html)
    title_match = TITLE_RE.search(raw_html)
    page_title = html_lib.unescape(title_match.group(1)).strip() if title_match else ""

    # 1. JSON-LD schema.org/JobPosting (melhor fidelidade)
    posting = _find_job_posting_ld(raw_html)
    if posting:
        title = str(posting.get("title") or "").strip()
        org = posting.get("hiringOrganization")
        company = ""
        if isinstance(org, dict):
            company = str(org.get("name") or "").strip()
        elif isinstance(org, str):
            company = org.strip()

        location = _extract_location_from_ld(posting)
        raw_desc = str(posting.get("description") or "")
        description = _html_to_clean_text(raw_desc)
        job_loc_type = str(posting.get("jobLocationType") or "").upper()
        is_remote = True if "TELECOMMUTE" in job_loc_type else None
        work_mode = infer_work_mode(
            location=location,
            title=title,
            description=description,
            is_remote=is_remote,
        )
        return ImportedJobDraft(
            url=url,
            title=title or _guess_title_from_url(url),
            company=company or metas.get("og:site_name") or _guess_company_from_url(url),
            location=location,
            work_mode=work_mode,
            description=description,
            partial=not bool(description.strip()),
            warning=None if description.strip() else "JSON-LD encontrado sem descrição completa.",
            extraction_method="json_ld",
        )

    # 2. HTML público + OpenGraph
    body_text = _html_to_clean_text(raw_html)
    body_lower = body_text.lower()
    is_js_blocked = (
        len(body_text) < 280
        or any(marker in body_lower for marker in JS_ONLY_MARKERS)
    )

    og_title = metas.get("og:title") or page_title
    og_site = metas.get("og:site_name") or ""

    # Heurística de separação "Cargo - Empresa" ou "Cargo | Empresa"
    title = ""
    company = og_site
    if og_title:
        for sep in (" | ", " - ", " — ", " at ", " na "):
            if sep in og_title:
                left, right = og_title.split(sep, 1)
                title = left.strip()
                if not company:
                    company = right.strip()
                break
        if not title:
            # Em SPAs como InHire, og:title costuma ser o nome da empresa
            slug_title = _guess_title_from_url(url)
            if is_js_blocked and slug_title:
                company = company or og_title
                title = slug_title
            else:
                title = og_title

    if not company:
        company = _guess_company_from_url(url)
    if not title:
        title = _guess_title_from_url(url)

    if is_js_blocked:
        return ImportedJobDraft(
            url=url,
            title=title,
            company=company,
            location="",
            work_mode=infer_work_mode(title=title),
            description="",
            partial=True,
            warning=(
                "Este portal carrega a descrição apenas via JavaScript/proteção no navegador. "
                "Já preenchi o que está público (empresa, título sugerido e link) — "
                "cole a descrição da vaga no campo abaixo e clique em Analisar Vaga."
            ),
            extraction_method="partial_meta",
        )

    work_mode = infer_work_mode(title=title, description=body_text)
    return ImportedJobDraft(
        url=url,
        title=title,
        company=company,
        location="",
        work_mode=work_mode,
        description=body_text[:12000],
        partial=False,
        warning=None,
        extraction_method="html",
    )


def fetch_job_from_url(
    url: str,
    http_client: httpx.Client | None = None,
) -> ImportedJobDraft:
    """Baixa o HTML público da URL da vaga e extrai os campos para o formulário."""
    clean_url = url.strip()
    parsed = urlparse(clean_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("Informe uma URL válida começando com http:// ou https://.")

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
    }

    owns_client = http_client is None
    client = http_client or httpx.Client(follow_redirects=True, timeout=15.0)
    try:
        response = client.get(clean_url, headers=headers)
        if response.status_code in {401, 403, 429}:
            return ImportedJobDraft(
                url=clean_url,
                title=_guess_title_from_url(clean_url),
                company=_guess_company_from_url(clean_url),
                work_mode="unknown",
                description="",
                partial=True,
                warning=(
                    f"O site retornou HTTP {response.status_code} (acesso restrito). "
                    "Preenchi o link e os dados básicos da URL — cole a descrição manualmente abaixo."
                ),
                extraction_method="url_fallback",
            )
        response.raise_for_status()
        return parse_job_html(clean_url, response.text)
    finally:
        if owns_client:
            client.close()
