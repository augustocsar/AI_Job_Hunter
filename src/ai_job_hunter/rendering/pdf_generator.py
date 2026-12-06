"""Geração de currículo PDF 100% ATS-friendly (1 coluna) compatível com Windows."""

from __future__ import annotations

import os
from io import BytesIO
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from ai_job_hunter.models.application import TailoredResume

PDF_LABELS = {
    "pt": {
        "summary": "Resumo Profissional",
        "skills": "Competências Técnicas",
        "experience": "Experiência Profissional",
        "projects": "Projetos Relevantes",
        "education": "Formação Acadêmica",
        "languages_certs": "Idiomas e Certificações",
        "languages": "Idiomas",
        "certifications": "Certificações",
        "technologies": "Tecnologias",
    },
    "es": {
        "summary": "Resumen Profesional",
        "skills": "Habilidades Técnicas",
        "experience": "Experiencia Profesional",
        "projects": "Proyectos Relevantes",
        "education": "Educación",
        "languages_certs": "Idiomas y Certificaciones",
        "languages": "Idiomas",
        "certifications": "Certificaciones",
        "technologies": "Tecnologías",
    },
    "en": {
        "summary": "Professional Summary",
        "skills": "Technical Skills",
        "experience": "Professional Experience",
        "projects": "Relevant Projects",
        "education": "Education",
        "languages_certs": "Languages & Certifications",
        "languages": "Languages",
        "certifications": "Certifications",
        "technologies": "Technologies",
    },
}


def render_ats_resume_html(
    tailored_resume: TailoredResume,
    template_path: Path,
    language: str = "en",
) -> str:
    """Renderiza o template HTML/CSS ATS-friendly usando Jinja2."""
    if not template_path.exists():
        raise FileNotFoundError(f"Template ATS não encontrado: {template_path}")

    lang_code = (language or "en").lower()[:2]
    labels = PDF_LABELS.get(lang_code, PDF_LABELS["en"])
    contact_items = [
        item
        for item in [
            tailored_resume.email,
            tailored_resume.phone,
            tailored_resume.location,
            tailored_resume.linkedin,
            tailored_resume.github,
            tailored_resume.portfolio,
        ]
        if item
    ]

    env = Environment(
        loader=FileSystemLoader(str(template_path.parent)),
        autoescape=select_autoescape(["html", "xml"]),
    )
    template = env.get_template(template_path.name)
    return template.render(
        resume=tailored_resume,
        labels=labels,
        language=lang_code,
        contact_items=contact_items,
    )


def generate_ats_resume_pdf(
    tailored_resume: TailoredResume,
    output_pdf_path: Path,
    template_path: Path,
    language: str = "en",
) -> Path:
    """Converte o HTML ATS-friendly em PDF via xhtml2pdf (puro Python no Windows)."""
    from xhtml2pdf import pisa

    html = render_ats_resume_html(
        tailored_resume=tailored_resume,
        template_path=template_path,
        language=language,
    )
    output_pdf_path.parent.mkdir(parents=True, exist_ok=True)

    buffer = BytesIO()
    status = pisa.CreatePDF(src=html, dest=buffer, encoding="utf-8")
    if status.err:
        raise RuntimeError(f"Falha ao gerar PDF ATS-friendly (xhtml2pdf err={status.err}).")

    tmp_path = output_pdf_path.with_suffix(".pdf.tmp")
    tmp_path.write_bytes(buffer.getvalue())
    os.replace(tmp_path, output_pdf_path)
    return output_pdf_path
