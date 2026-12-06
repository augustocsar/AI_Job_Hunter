"""Leitura de currículos em PDF, DOCX, Markdown e texto puro."""

from __future__ import annotations

import hashlib
from pathlib import Path


def load_resume_text(resume_path: Path) -> str:
    """Extrai texto limpo de um arquivo .pdf, .docx, .md ou .txt."""
    if not resume_path.exists():
        raise FileNotFoundError(f"Currículo não encontrado em: {resume_path}")

    suffix = resume_path.suffix.lower()
    if suffix in {".md", ".txt"}:
        text = resume_path.read_text(encoding="utf-8")
    elif suffix == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(str(resume_path))
        pages = [(page.extract_text() or "").strip() for page in reader.pages]
        text = "\n\n".join(p for p in pages if p)
    elif suffix == ".docx":
        from docx import Document

        doc = Document(str(resume_path))
        paragraphs = [p.text.strip() for p in doc.paragraphs if p.text and p.text.strip()]
        text = "\n".join(paragraphs)
    else:
        raise ValueError(
            f"Formato de currículo não suportado ({suffix}). Use .pdf, .docx, .md ou .txt."
        )

    cleaned = text.strip()
    if not cleaned:
        raise ValueError(f"Não foi possível extrair texto do currículo: {resume_path}")
    return cleaned


def compute_text_sha256(text: str) -> str:
    """Calcula hash SHA-256 do texto do currículo para cache determinístico."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
