"""Testes unitários offline para renderização HTML e geração de PDF ATS-friendly."""

from pathlib import Path

from pypdf import PdfReader

from ai_job_hunter.models.application import TailoredExperience, TailoredResume
from ai_job_hunter.models.profile import EducationItem, ProjectItem
from ai_job_hunter.rendering.pdf_generator import generate_ats_resume_pdf, render_ats_resume_html


def _sample_tailored_resume() -> TailoredResume:
    return TailoredResume(
        full_name="Augusto Silva",
        headline="Senior Python & AI Engineer",
        email="augusto@example.com",
        location="São Paulo, Brazil (Remote)",
        linkedin="linkedin.com/in/augusto",
        github="github.com/augusto",
        professional_summary="Backend and AI Engineer specializing in Python, FastAPI and multi-agent LLM workflows.",
        skill_groups={
            "Languages & Backend": ["Python", "FastAPI", "Pydantic", "PostgreSQL"],
            "AI & Agents": ["CrewAI", "RAG", "OpenAI API", "Gemini API"],
        },
        experiences=[
            TailoredExperience(
                role="Senior Python Engineer",
                company="CloudScale Tech",
                location="Remote",
                period="2022 - Present",
                bullets=[
                    "Architected Python microservices with FastAPI handling high-throughput APIs.",
                    "Built automated LLM extraction and evaluation pipelines with Pydantic validation.",
                ],
            )
        ],
        projects=[
            ProjectItem(
                name="AI_Job_Hunter",
                description="Multi-agent job discovery and ATS resume tailoring pipeline.",
                technologies=["Python", "CrewAI", "Streamlit"],
            )
        ],
        education=[
            EducationItem(
                degree="B.Sc. in Computer Science",
                institution="Universidade Federal",
                period="2016 - 2020",
            )
        ],
        languages=["Portuguese (Native)", "English (Advanced)"],
        certifications=["AWS Certified Developer"],
    )


def test_render_html_and_generate_extractable_ats_pdf(tmp_path: Path) -> None:
    template = Path(__file__).resolve().parents[1] / "templates" / "resume_ats.html"
    resume = _sample_tailored_resume()

    html = render_ats_resume_html(resume, template_path=template, language="en")
    assert "Augusto Silva" in html
    assert "Professional Summary" in html

    pdf_path = tmp_path / "tailored_resume.pdf"
    generate_ats_resume_pdf(resume, output_pdf_path=pdf_path, template_path=template, language="en")

    assert pdf_path.exists()
    raw_bytes = pdf_path.read_bytes()
    assert raw_bytes.startswith(b"%PDF")

    # Valida que um leitor ATS/PDF consegue extrair o texto fielmente (1 coluna limpa)
    reader = PdfReader(str(pdf_path))
    extracted = "\n".join(page.extract_text() or "" for page in reader.pages)
    assert "Augusto Silva" in extracted
    assert "CloudScale Tech" in extracted
    assert "FastAPI" in extracted
