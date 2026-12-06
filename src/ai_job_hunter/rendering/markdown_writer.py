"""Geração de relatórios Markdown (summary.md, analysis.md, application_pack.md e tailored_resume.md)."""

from __future__ import annotations

from pathlib import Path

from ai_job_hunter.models.application import ApplicationPackage
from ai_job_hunter.models.evaluation import JobEvaluation, JobIndexEntry
from ai_job_hunter.models.job import ParsedJob, RawJob

RECOMMENDATION_PT = {
    "strong_apply": "Candidatura Forte",
    "apply": "Recomendada",
    "consider": "Avaliar",
    "skip": "Descartar",
}

RESUME_SECTION_LABELS = {
    "pt": {
        "summary": "Resumo Profissional",
        "skills": "Competências Técnicas",
        "experience": "Experiência Profissional",
        "projects": "Projetos Relevantes",
        "education": "Formação Acadêmica",
        "languages": "Idiomas",
        "certifications": "Certificações",
    },
    "es": {
        "summary": "Resumen Profesional",
        "skills": "Habilidades Técnicas",
        "experience": "Experiencia Profesional",
        "projects": "Proyectos Relevantes",
        "education": "Educación",
        "languages": "Idiomas",
        "certifications": "Certificaciones",
    },
    "en": {
        "summary": "Professional Summary",
        "skills": "Technical Skills",
        "experience": "Professional Experience",
        "projects": "Relevant Projects",
        "education": "Education",
        "languages": "Languages",
        "certifications": "Certifications",
    },
}


def write_analysis_markdown(
    output_path: Path,
    raw_job: RawJob,
    parsed_job: ParsedJob,
    evaluation: JobEvaluation,
) -> Path:
    """Escreve analysis.md detalhado em PT-BR."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    mr = evaluation.match_result
    ca = evaluation.career_analysis
    dims = mr.dimensions
    weights = mr.weights_used

    lines: list[str] = [
        f"# {raw_job.title} — {raw_job.company}",
        "",
        f"- **Score Final:** `{mr.final_score:.1f} / 100` (Bruto: `{mr.raw_score:.1f}`)",
        f"- **Recomendação:** `{RECOMMENDATION_PT.get(ca.recommendation, ca.recommendation)}` (`should_apply={ca.should_apply}`)",
        f"- **Fonte:** `{raw_job.source}` (Fontes consolidadas: `{', '.join(raw_job.raw_metadata.get('merged_sources', [raw_job.source]))}`)",
        f"- **Localização / Modalidade:** {raw_job.location or 'N/A'} | `{parsed_job.work_mode if parsed_job.work_mode != 'unknown' else raw_job.work_mode}`",
        f"- **Senioridade:** `{parsed_job.seniority}` | **Idioma da vaga:** `{parsed_job.detected_language}`",
        f"- **Salário informado:** {raw_job.salary_raw or 'Não informado'}",
        f"- **URL:** {raw_job.url or 'Não informada'}",
        "",
    ]

    if mr.dealbreaker_flags:
        lines.append("## Alertas de Dealbreakers")
        lines.append("")
        for flag in mr.dealbreaker_flags:
            lines.append(f"- {flag}")
        lines.append(f"- **Penalidade aplicada:** `-{mr.dealbreaker_penalty_applied:.1f}` pontos")
        lines.append("")

    lines.extend(
        [
            "## Resumo da Vaga (PT-BR)",
            "",
            parsed_job.summary_pt or "_Sem resumo extraído._",
            "",
            "## Rubrica de Compatibilidade",
            "",
            "| Dimensão | Nota (0-100) | Peso | Justificativa |",
            "| :--- | :---: | :---: | :--- |",
            f"| Stack Técnica | {dims.technical_stack_score:.1f} | {weights['technical_stack']:.0%} | {dims.technical_stack_reason} |",
            f"| Senioridade & Experiência | {dims.seniority_experience_score:.1f} | {weights['seniority_experience']:.0%} | {dims.seniority_experience_reason} |",
            f"| Domínio & Responsabilidades | {dims.domain_responsibilities_score:.1f} | {weights['domain_responsibilities']:.0%} | {dims.domain_responsibilities_reason} |",
            f"| Idioma, Cultura & Modalidade | {dims.language_culture_mode_score:.1f} | {weights['language_culture_mode']:.0%} | {dims.language_culture_mode_reason} |",
            "",
            "## Requisitos & Skills",
            "",
            f"- **Skills atendidas:** {', '.join(dims.matched_skills) or 'Nenhuma listada'}",
            f"- **Requisitos obrigatórios faltantes:** {', '.join(dims.missing_required_skills) or 'Nenhum'}",
            f"- **Diferenciais faltantes:** {', '.join(dims.missing_nice_to_have_skills) or 'Nenhum'}",
            f"- **Tecnologias detectadas:** {', '.join(parsed_job.technologies) or 'Nenhuma'}",
            "",
            "## Parecer Estratégico (Career Analyst — PT-BR)",
            "",
            f"**Resumo Executivo:** {ca.executive_summary}",
            "",
            "### Pontos Fortes",
        ]
    )
    lines.extend([f"- {item}" for item in ca.strengths] or ["- Nenhum ponto forte destacado."])

    lines.extend(["", "### Gaps e Riscos"])
    lines.extend([f"- {item}" for item in ca.gaps_and_risks] or ["- Nenhum risco crítico listado."])

    lines.extend(["", "### Dicas de Mitigação"])
    lines.extend([f"- {item}" for item in ca.mitigation_tips] or ["- Nenhuma dica adicional."])

    lines.extend(["", "### Veredito", "", ca.verdict_rationale, ""])
    output_path.write_text("\n".join(lines), encoding="utf-8")
    return output_path


def write_application_pack_markdown(
    output_path: Path,
    raw_job: RawJob,
    package: ApplicationPackage,
) -> Path:
    """Escreve application_pack.md com ajustes ATS, cover letter e mensagem LinkedIn."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = [
        f"# Application Pack — {raw_job.title} @ {raw_job.company}",
        "",
        f"- **Idioma do pacote:** `{package.output_language}`",
        f"- **Palavras-chave ATS prioritárias:** {', '.join(package.ats_keywords_to_highlight) or 'N/A'}",
        "",
        "## Ajustes Recomendados no Currículo",
        "",
    ]

    if package.resume_adjustments:
        lines.extend(
            [
                "| Seção | Foco Original | Reescrita Sugerida | Motivo |",
                "| :--- | :--- | :--- | :--- |",
            ]
        )
        for adj in package.resume_adjustments:
            sec = adj.section.replace("|", "/")
            orig = adj.original_focus.replace("|", "/").replace("\n", " ")
            sug = adj.suggested_rewrite.replace("|", "/").replace("\n", " ")
            rea = adj.reason.replace("|", "/").replace("\n", " ")
            lines.append(f"| {sec} | {orig} | {sug} | {rea} |")
    else:
        lines.append("_Nenhum ajuste adicional listado._")

    lines.extend(
        [
            "",
            "## Cover Letter / Carta de Apresentação",
            "",
            package.cover_letter.strip(),
            "",
            "## Mensagem para Recrutador no LinkedIn",
            "",
            package.linkedin_recruiter_message.strip(),
            "",
        ]
    )
    output_path.write_text("\n".join(lines), encoding="utf-8")
    return output_path


def write_tailored_resume_markdown(output_path: Path, package: ApplicationPackage) -> Path:
    """Escreve tailored_resume.md pronto para revisão ou cópia."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    lang = (package.output_language or "en").lower()[:2]
    labels = RESUME_SECTION_LABELS.get(lang, RESUME_SECTION_LABELS["en"])
    resume = package.tailored_resume

    contacts = [
        item
        for item in [
            resume.email,
            resume.phone,
            resume.location,
            resume.linkedin,
            resume.github,
            resume.portfolio,
        ]
        if item
    ]

    lines: list[str] = [f"# {resume.full_name}", ""]
    if resume.headline:
        lines.append(f"**{resume.headline}**")
    if contacts:
        lines.append(" | ".join(contacts))
    lines.append("")

    if resume.professional_summary:
        lines.extend([f"## {labels['summary']}", "", resume.professional_summary, ""])

    if resume.skill_groups:
        lines.extend([f"## {labels['skills']}", ""])
        for group, items in resume.skill_groups.items():
            if items:
                lines.append(f"- **{group}:** {', '.join(items)}")
        lines.append("")

    if resume.experiences:
        lines.extend([f"## {labels['experience']}", ""])
        for exp in resume.experiences:
            loc = f" | {exp.location}" if exp.location else ""
            lines.append(f"### {exp.role} — {exp.company}")
            lines.append(f"*{exp.period}{loc}*")
            lines.append("")
            for bullet in exp.bullets:
                lines.append(f"- {bullet}")
            lines.append("")

    if resume.projects:
        lines.extend([f"## {labels['projects']}", ""])
        for proj in resume.projects:
            link = f" ({proj.link})" if proj.link else ""
            lines.append(f"### {proj.name}{link}")
            lines.append(proj.description)
            if proj.technologies:
                lines.append(f"- **Stack:** {', '.join(proj.technologies)}")
            lines.append("")

    if resume.education:
        lines.extend([f"## {labels['education']}", ""])
        for edu in resume.education:
            period = f" ({edu.period})" if edu.period else ""
            lines.append(f"- **{edu.degree}** — {edu.institution}{period}")
        lines.append("")

    if resume.languages:
        lines.extend([f"## {labels['languages']}", "", ", ".join(resume.languages), ""])

    if resume.certifications:
        lines.extend([f"## {labels['certifications']}", ""])
        for cert in resume.certifications:
            lines.append(f"- {cert}")
        lines.append("")

    output_path.write_text("\n".join(lines), encoding="utf-8")
    return output_path


def write_run_summary_markdown(
    *,
    summary_path: Path,
    run_date: str,
    entries: list[JobIndexEntry],
    counts_by_source: dict[str, int],
    duplicates_removed: int,
    skipped_already_seen: int,
    source_errors: dict[str, str],
    job_errors: dict[str, str],
) -> Path:
    """Escreve outputs/YYYY-MM-DD/summary.md com ranking consolidado da execução."""
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    run_dir = summary_path.parent

    sources_summary = (
        ", ".join(f"{src}: {cnt}" for src, cnt in counts_by_source.items()) or "Nenhuma"
    )
    lines: list[str] = [
        f"# Resumo da Rodada — {run_date}",
        "",
        f"- **Coletadas por fonte:** {sources_summary}",
        f"- **Duplicatas removidas no lote (cross-source):** {duplicates_removed}",
        f"- **Vagas já vistas (puladas pelo índice):** {skipped_already_seen}",
        f"- **Vagas analisadas nesta rodada:** {len(entries)}",
        f"- **Pacotes + PDF gerados:** {sum(1 for e in entries if e.has_application_pack)}",
        "",
        "## Ranking de Vagas",
        "",
    ]

    if entries:
        lines.extend(
            [
                "| # | Score | Recomendação | Cargo | Empresa | Modalidade | Fonte | Artefatos |",
                "| :-: | :-: | :--- | :--- | :--- | :---: | :--- | :--- |",
            ]
        )
        for idx, entry in enumerate(entries, start=1):
            job_dir = Path(entry.output_dir)
            try:
                rel_dir = job_dir.relative_to(run_dir).as_posix()
            except ValueError:
                rel_dir = job_dir.as_posix()
            links = [f"[Análise]({rel_dir}/analysis.md)"]
            if entry.has_application_pack:
                links.append(f"[Pack]({rel_dir}/application_pack.md)")
                links.append(f"[CV PDF]({rel_dir}/tailored_resume.pdf)")
            rec_label = RECOMMENDATION_PT.get(entry.recommendation, entry.recommendation)
            lines.append(
                f"| {idx} | **{entry.final_score:.1f}** | {rec_label} | "
                f"{entry.title.replace('|', '/')} | {entry.company.replace('|', '/')} | "
                f"{entry.work_mode} | {', '.join(entry.merged_sources or [entry.source])} | "
                f"{' · '.join(links)} |"
            )
    else:
        lines.append("_Nenhuma vaga nova foi processada nesta execução._")

    if source_errors:
        lines.extend(["", "## Erros em Fontes de Coleta", ""])
        for src, msg in source_errors.items():
            lines.append(f"- **{src}:** {msg}")

    if job_errors:
        lines.extend(["", "## Erros no Processamento de Vagas", ""])
        for job_label, msg in job_errors.items():
            lines.append(f"- **{job_label}:** {msg}")

    lines.append("")
    summary_path.write_text("\n".join(lines), encoding="utf-8")
    return summary_path
