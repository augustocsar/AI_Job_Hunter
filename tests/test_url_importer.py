"""Testes unitários offline para importação de vaga via URL (JSON-LD, HTML e SPA)."""

import httpx

from ai_job_hunter.collectors.url_importer import fetch_job_from_url, parse_job_html


def test_parse_job_html_extracts_json_ld_job_posting() -> None:
    sample_html = """
    <html>
      <head>
        <title>AI Engineer | Acme</title>
        <script type="application/ld+json">
        {
          "@context": "https://schema.org/",
          "@type": "JobPosting",
          "title": "Senior AI Engineer",
          "hiringOrganization": {"@type": "Organization", "name": "Acme Labs"},
          "jobLocationType": "TELECOMMUTE",
          "jobLocation": {"@type": "Place", "address": {"addressLocality": "São Paulo", "addressCountry": "BR"}},
          "description": "<p>Build LLM agents with <b>Python</b> and FastAPI.</p><ul><li>RAG</li><li>CrewAI</li></ul>"
        }
        </script>
      </head>
      <body></body>
    </html>
    """
    draft = parse_job_html("https://jobs.acme.com/senior-ai-engineer", sample_html)
    assert draft.partial is False
    assert draft.extraction_method == "json_ld"
    assert draft.title == "Senior AI Engineer"
    assert draft.company == "Acme Labs"
    assert draft.location == "São Paulo, BR"
    assert draft.work_mode == "remote"
    assert "Python" in draft.description
    assert "CrewAI" in draft.description


def test_parse_job_html_handles_inhire_js_spa_gracefully() -> None:
    inhire_html = """
    <html>
      <head>
        <title>MJV Technology &amp; Innovation</title>
        <meta property="og:title" content="MJV Technology &amp; Innovation" />
      </head>
      <body>This website need Javascript. Please turn it on.</body>
    </html>
    """
    url = "https://mjv.inhire.app/vagas/6bbbb0db-c878-4997-8d59-0e4d02186283/estagiarioa-agentes-ia?source=linkedin"
    draft = parse_job_html(url, inhire_html)
    assert draft.partial is True
    assert draft.company == "MJV Technology & Innovation"
    assert "Agentes Ia" in draft.title
    assert draft.url == url
    assert draft.warning is not None


def test_fetch_job_from_url_handles_403_without_crashing() -> None:
    client = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(403)))
    draft = fetch_job_from_url(
        "https://empresa.gupy.io/jobs/12345/engenheiro-ia",
        http_client=client,
    )
    assert draft.partial is True
    assert draft.company == "Empresa"
    assert "Engenheiro Ia" in draft.title
    assert "403" in (draft.warning or "")
