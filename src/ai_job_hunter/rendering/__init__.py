"""Renderização de relatórios Markdown e currículos PDF ATS-friendly."""

from ai_job_hunter.rendering.markdown_writer import (
    write_analysis_markdown,
    write_application_pack_markdown,
    write_run_summary_markdown,
    write_tailored_resume_markdown,
)
from ai_job_hunter.rendering.pdf_generator import generate_ats_resume_pdf, render_ats_resume_html

__all__ = [
    "generate_ats_resume_pdf",
    "render_ats_resume_html",
    "write_analysis_markdown",
    "write_application_pack_markdown",
    "write_run_summary_markdown",
    "write_tailored_resume_markdown",
]
