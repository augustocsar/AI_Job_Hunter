"""Dashboard local em Streamlit (Executar Busca, Vaga Avulsa, Ranking & Análises)."""

from __future__ import annotations

import json
from pathlib import Path

import streamlit as st

from ai_job_hunter.collectors.manual import build_manual_job
from ai_job_hunter.config import AppContext
from ai_job_hunter.crew.flow import (
    generate_application_package_for_job,
    process_single_job,
    resolve_backend,
    run_job_hunter_flow,
)
from ai_job_hunter.models.application import ApplicationPackage
from ai_job_hunter.models.evaluation import JobEvaluation, JobIndexEntry, JobStatus
from ai_job_hunter.models.job import ParsedJob, WorkMode
from ai_job_hunter.profile.extractor import load_candidate_profile
from ai_job_hunter.storage.index_store import IndexStore

STATUS_OPTIONS: list[JobStatus] = ["nova", "salva", "aplicada", "entrevista", "descartada"]
RECOMMENDATION_LABELS = {
    "strong_apply": "Candidatura Forte",
    "apply": "Recomendada",
    "consider": "Avaliar",
    "skip": "Descartar",
}


def _score_badge(score: float, blocked: bool = False) -> str:
    if blocked or score < 50:
        return f"🔴 {score:.1f}"
    if score >= 80:
        return f"🟢 {score:.1f}"
    if score >= 70:
        return f"🔵 {score:.1f}"
    return f"🟡 {score:.1f}"


def _load_json_safe(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _render_sidebar(ctx: AppContext, store: IndexStore) -> None:
    st.sidebar.title("🎯 AI_Job_Hunter")
    st.sidebar.caption("CrewAI Flows · Apify · Adzuna")

    resume_path = ctx.resolve_resume_path()
    st.sidebar.subheader("Perfil & Currículo")
    if resume_path.exists():
        st.sidebar.success(f"Currículo: `{resume_path.name}`")
    else:
        st.sidebar.warning(
            f"Currículo não encontrado em `{ctx.profile_config.resume_path}`. "
            "Configure `config/profile.yaml` ou informe o caminho ao executar."
        )

    all_entries = store.all_entries()
    min_cut = ctx.profile_config.scoring.min_score_to_apply
    col1, col2 = st.sidebar.columns(2)
    col1.metric("Indexadas", len(all_entries))
    col2.metric("Recomendadas", sum(1 for e in all_entries if e.final_score >= min_cut and e.should_apply))
    col3, col4 = st.sidebar.columns(2)
    col3.metric("Novas", sum(1 for e in all_entries if e.status == "nova"))
    col4.metric("Aplicadas", sum(1 for e in all_entries if e.status == "aplicada"))

    st.sidebar.divider()
    st.sidebar.subheader("Credenciais (.env)")
    creds = ctx.env.credential_status()
    st.sidebar.markdown(
        "\n".join(
            [
                f"- **LLM FAST (`{ctx.env.llm_fast}`):** {'✅' if ctx.env.has_llm_key_for_model(ctx.env.llm_fast) else '⚠️ Ausente'}",
                f"- **LLM SMART (`{ctx.env.llm_smart}`):** {'✅' if ctx.env.has_llm_key_for_model(ctx.env.llm_smart) else '⚠️ Ausente'}",
                f"- **Apify:** {'✅ Configurado' if creds['apify'] else '⚠️ Ausente'}",
                f"- **Adzuna:** {'✅ Configurado' if creds['adzuna'] else '⚠️ Ausente'}",
            ]
        )
    )


def _render_tab_run_search(ctx: AppContext) -> None:
    st.subheader("Executar Busca Sob Demanda")
    st.caption(
        "Selecione individualmente quais fontes executar. As vagas são normalizadas, "
        "deduplicadas entre fontes e salvas incrementalmente."
    )

    col_src1, col_src2, col_src3, col_src4 = st.columns(4)
    use_linkedin = col_src1.checkbox(
        "Apify LinkedIn", value=ctx.search_config.sources.apify_linkedin.enabled
    )
    use_indeed = col_src2.checkbox(
        "Apify Indeed", value=ctx.search_config.sources.apify_indeed.enabled
    )
    use_adzuna = col_src3.checkbox(
        "Adzuna API", value=ctx.search_config.sources.adzuna.enabled
    )
    use_dry_run = col_src4.checkbox("Modo Dry-Run (mock)", value=False)

    col_cfg1, col_cfg2, col_cfg3 = st.columns(3)
    limit = col_cfg1.slider(
        "Limite por fonte",
        min_value=1,
        max_value=50,
        value=ctx.search_config.defaults.max_jobs_per_source,
    )
    min_score = col_cfg2.slider(
        "Score mínimo (Application Assistant)",
        min_value=0,
        max_value=100,
        value=int(ctx.profile_config.scoring.min_score_to_apply),
    )
    force_reprocess = col_cfg3.checkbox("Forçar reanálise de vagas já vistas", value=False)

    mock_llm = st.checkbox(
        "Simular LLMs offline (--mock-llm, sem gasto de tokens — útil para testar)",
        value=False,
    )
    resume_override_text = st.text_input(
        "Caminho do currículo (opcional — deixe em branco para usar config/profile.yaml)",
        value="",
    )

    if st.button("🚀 Iniciar Busca e Análise", type="primary"):
        selected: list[str] = []
        if use_dry_run:
            selected = ["dry_run"]
        else:
            if use_linkedin:
                selected.append("apify_linkedin")
            if use_indeed:
                selected.append("apify_indeed")
            if use_adzuna:
                selected.append("adzuna")

        if not selected:
            st.error("Selecione ao menos uma fonte de coleta.")
            return

        progress_bar = st.progress(0.0)
        status_placeholder = st.empty()
        logs: list[str] = []

        def _on_progress(message: str, current: int, total: int) -> None:
            logs.append(message)
            status_placeholder.info(message)
            ratio = (current / total) if total > 0 else 0.0
            progress_bar.progress(min(1.0, max(0.0, ratio)))

        try:
            resume_override = Path(resume_override_text).resolve() if resume_override_text.strip() else None
            report = run_job_hunter_flow(
                ctx=ctx,
                selected_sources=selected,
                limit_per_source=limit,
                min_score_override=float(min_score),
                dry_run=use_dry_run,
                force=force_reprocess,
                mock_llm=mock_llm,
                resume_path_override=resume_override,
                on_progress=_on_progress,
            )
        except Exception as exc:
            st.error(f"Falha ao executar pipeline: {exc}")
            return

        st.success(
            f"Rodada `{report.run_date}` finalizada! "
            f"Processadas: **{report.processed_count}** | "
            f"Duplicatas no lote: **{report.duplicates_removed_in_batch}** | "
            f"Já vistas (puladas): **{report.skipped_already_seen}** | "
            f"Pacotes + PDF gerados: **{report.packages_generated_count}**"
        )
        if report.summary_path:
            st.caption(f"Resumo consolidado salvo em: `{report.summary_path}`")
        if report.source_errors:
            for src, err in report.source_errors.items():
                st.warning(f"Erro na fonte `{src}`: {err}")
        if report.job_errors:
            for label, err in report.job_errors.items():
                st.error(f"Erro na vaga `{label}`: {err}")
        with st.expander("Logs da execução"):
            st.text("\n".join(logs))


def _render_tab_manual_job(ctx: AppContext, store: IndexStore) -> None:
    st.subheader("Analisar Vaga Avulsa")
    st.caption(
        "Cole uma oportunidade encontrada manualmente para rodar a pipeline completa "
        "(Parser -> Matcher -> Career Analyst -> Application Assistant + PDF)."
    )

    with st.form("manual_job_form"):
        col1, col2 = st.columns(2)
        title = col1.text_input("Título da vaga *")
        company = col2.text_input("Empresa *")

        col3, col4, col5 = st.columns(3)
        location = col3.text_input("Localização (opcional)", value="")
        work_mode = col4.selectbox("Modalidade", options=["unknown", "remote", "hybrid", "onsite"])
        url = col5.text_input("URL da vaga (opcional)", value="")

        description = st.text_area("Descrição completa da vaga *", height=220)
        col_opt1, col_opt2 = st.columns(2)
        force_pack = col_opt1.checkbox("Gerar pacote + PDF mesmo abaixo do score mínimo", value=False)
        mock_llm = col_opt2.checkbox("Simular LLMs offline (--mock-llm)", value=False)
        submitted = st.form_submit_button("🔎 Analisar Vaga", type="primary")

    if submitted:
        if not title.strip() or not company.strip() or not description.strip():
            st.error("Preencha título, empresa e descrição completa da vaga.")
            return
        try:
            profile, _ = load_candidate_profile(
                resume_path=ctx.resolve_resume_path(),
                cache_path=ctx.resume_cache_path,
                env=ctx.env,
                use_llm=not mock_llm,
            )
            backend = resolve_backend(ctx, mock_llm=mock_llm)
            typed_mode: WorkMode = work_mode  # type: ignore[assignment]
            raw_job = build_manual_job(
                title=title,
                company=company,
                description=description,
                url=url or None,
                location=location or None,
                work_mode=typed_mode,
            )
            with st.spinner("Executando agentes CrewAI para a vaga..."):
                outcome = process_single_job(
                    ctx=ctx,
                    raw_job=raw_job,
                    profile=profile,
                    index_store=store,
                    backend=backend,
                    force_pack=force_pack,
                )
        except Exception as exc:
            st.error(f"Erro ao analisar vaga avulsa: {exc}")
            return

        st.success(
            f"Análise concluída! Score: **{outcome.evaluation.match_result.final_score:.1f}/100** "
            f"({RECOMMENDATION_LABELS.get(outcome.evaluation.career_analysis.recommendation, outcome.evaluation.career_analysis.recommendation)})"
        )
        st.markdown(f"**Resumo Executivo (PT-BR):** {outcome.evaluation.career_analysis.executive_summary}")
        if outcome.pdf_path and Path(outcome.pdf_path).exists():
            pdf_bytes = Path(outcome.pdf_path).read_bytes()
            st.download_button(
                "📄 Baixar Currículo Adaptado (PDF ATS)",
                data=pdf_bytes,
                file_name=f"CV_{company}_{title}.pdf".replace(" ", "_"),
                mime="application/pdf",
            )


def _render_job_details(ctx: AppContext, store: IndexStore, entry: JobIndexEntry) -> None:
    job_dir = Path(entry.output_dir)
    parsed_data = _load_json_safe(job_dir / "parsed_job.json")
    eval_data = _load_json_safe(job_dir / "evaluation.json")
    pack_data = _load_json_safe(job_dir / "application_pack.json")

    parsed_job = ParsedJob.model_validate(parsed_data) if parsed_data else None
    evaluation = JobEvaluation.model_validate(eval_data) if eval_data else None
    package = ApplicationPackage.model_validate(pack_data) if pack_data else None

    head_col1, head_col2 = st.columns([3, 1])
    with head_col1:
        st.markdown(f"### {entry.title} — {entry.company}")
        meta_parts = [
            f"Score: **{_score_badge(entry.final_score, bool(entry.dealbreaker_flags))}**",
            f"Recomendação: **{RECOMMENDATION_LABELS.get(entry.recommendation, entry.recommendation)}**",
            f"Modalidade: `{entry.work_mode}`",
            f"Idioma: `{entry.detected_language}`",
            f"Fontes: `{', '.join(entry.merged_sources or [entry.source])}`",
        ]
        st.markdown(" · ".join(meta_parts))
        if entry.url:
            st.markdown(f"[Abrir link original da vaga]({entry.url})")

    with head_col2:
        current_idx = STATUS_OPTIONS.index(entry.status) if entry.status in STATUS_OPTIONS else 0
        new_status = st.selectbox(
            "Status da candidatura",
            options=STATUS_OPTIONS,
            index=current_idx,
            key=f"status_{entry.job_id}",
        )
        if new_status != entry.status:
            store.update_status(entry.job_id, new_status)
            st.toast(f"Status atualizado para '{new_status}'")
            st.rerun()

    if evaluation is None:
        st.warning("Arquivo evaluation.json não encontrado para esta vaga.")
        return

    mr = evaluation.match_result
    ca = evaluation.career_analysis
    dims = mr.dimensions

    if mr.dealbreaker_flags:
        st.error("**Dealbreakers acionados:**\n" + "\n".join(f"- {f}" for f in mr.dealbreaker_flags))

    dcol1, dcol2, dcol3, dcol4 = st.columns(4)
    dcol1.metric("Stack Técnica", f"{dims.technical_stack_score:.0f}/100")
    dcol2.metric("Senioridade", f"{dims.seniority_experience_score:.0f}/100")
    dcol3.metric("Domínio", f"{dims.domain_responsibilities_score:.0f}/100")
    dcol4.metric("Idioma/Modo", f"{dims.language_culture_mode_score:.0f}/100")

    sub_tab1, sub_tab2, sub_tab3 = st.tabs(
        ["Análise de Carreira (PT-BR)", "Requisitos Extraídos", "Pacote de Candidatura & PDF"]
    )

    with sub_tab1:
        st.markdown(f"**Resumo Executivo:** {ca.executive_summary}")
        c_str, c_gap = st.columns(2)
        with c_str:
            st.markdown("**Pontos Fortes**")
            for item in ca.strengths:
                st.markdown(f"- ✅ {item}")
        with c_gap:
            st.markdown("**Gaps e Riscos**")
            for item in ca.gaps_and_risks:
                st.markdown(f"- ⚠️ {item}")
        st.markdown("**Dicas de Mitigação**")
        for tip in ca.mitigation_tips:
            st.markdown(f"- 💡 {tip}")
        st.markdown(f"**Veredito:** {ca.verdict_rationale}")

    with sub_tab2:
        if parsed_job:
            st.markdown(f"**Resumo da vaga (PT-BR):** {parsed_job.summary_pt}")
            st.markdown(f"**Senioridade:** `{parsed_job.seniority}` | **Salário:** `{parsed_job.salary_min} - {parsed_job.salary_max} {parsed_job.salary_currency or ''}`")
        rcol1, rcol2 = st.columns(2)
        with rcol1:
            st.markdown("**Skills Atendidas**")
            st.write(", ".join(dims.matched_skills) or "Nenhuma listada")
        with rcol2:
            st.markdown("**Requisitos Obrigatórios Faltantes**")
            st.write(", ".join(dims.missing_required_skills) or "Nenhum")
        if dims.missing_nice_to_have_skills:
            st.markdown("**Diferenciais Faltantes**")
            st.write(", ".join(dims.missing_nice_to_have_skills))

    with sub_tab3:
        pdf_file = Path(entry.pdf_path) if entry.pdf_path else (job_dir / "tailored_resume.pdf")
        md_resume_file = job_dir / "tailored_resume.md"

        if package is not None:
            dl_col1, dl_col2 = st.columns(2)
            if pdf_file.exists():
                dl_col1.download_button(
                    "📄 Baixar Currículo Adaptado (PDF ATS)",
                    data=pdf_file.read_bytes(),
                    file_name=f"CV_{entry.company}_{entry.title}.pdf".replace(" ", "_"),
                    mime="application/pdf",
                    key=f"dl_pdf_{entry.job_id}",
                )
            if md_resume_file.exists():
                dl_col2.download_button(
                    "📝 Baixar Currículo Adaptado (Markdown)",
                    data=md_resume_file.read_text(encoding="utf-8"),
                    file_name=f"CV_{entry.company}_{entry.title}.md".replace(" ", "_"),
                    mime="text/markdown",
                    key=f"dl_md_{entry.job_id}",
                )

            st.markdown(f"**Idioma do pacote:** `{package.output_language}`")
            st.markdown(
                "**Palavras-chave ATS prioritárias:** "
                + (", ".join(package.ats_keywords_to_highlight) or "N/A")
            )

            if package.resume_adjustments:
                st.markdown("**Ajustes Sugeridos no Currículo**")
                for adj in package.resume_adjustments:
                    st.markdown(
                        f"- **{adj.section}:** _{adj.original_focus}_ → **{adj.suggested_rewrite}** ({adj.reason})"
                    )

            st.markdown("**Carta de Apresentação (Cover Letter)**")
            st.code(package.cover_letter, language=None)

            st.markdown("**Mensagem para Recrutador no LinkedIn**")
            st.code(package.linkedin_recruiter_message, language=None)

            if md_resume_file.exists():
                with st.expander("Prévia do Currículo Adaptado (Markdown)"):
                    st.markdown(md_resume_file.read_text(encoding="utf-8"))
        else:
            st.info(
                "Esta vaga ainda não possui pacote de candidatura (ficou abaixo do corte ou foi bloqueada)."
            )
            mock_on_demand = st.checkbox(
                "Usar backend offline (--mock-llm)", value=False, key=f"mock_pack_{entry.job_id}"
            )
            if st.button("✨ Gerar Pacote de Candidatura e PDF Agora", key=f"gen_pack_{entry.job_id}"):
                try:
                    profile, _ = load_candidate_profile(
                        resume_path=ctx.resolve_resume_path(),
                        cache_path=ctx.resume_cache_path,
                        env=ctx.env,
                        use_llm=not mock_on_demand,
                    )
                    backend = resolve_backend(ctx, mock_llm=mock_on_demand)
                    with st.spinner("Gerando pacote personalizado e PDF ATS..."):
                        generate_application_package_for_job(
                            ctx=ctx,
                            job_id=entry.job_id,
                            profile=profile,
                            index_store=store,
                            backend=backend,
                        )
                    st.success("Pacote e PDF gerados com sucesso!")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Erro ao gerar pacote: {exc}")


def _render_tab_ranking(ctx: AppContext, store: IndexStore) -> None:
    st.subheader("Ranking & Análises")

    all_entries = store.all_entries()
    if not all_entries:
        st.info("Nenhuma vaga indexada ainda. Execute uma busca na aba 'Executar Busca' ou analise uma vaga avulsa.")
        return

    f1, f2, f3 = st.columns(3)
    min_score = f1.slider("Score mínimo", 0, 100, 0)
    search_query = f2.text_input("Buscar por cargo, empresa ou local", value="")
    statuses = f3.multiselect("Status", options=STATUS_OPTIONS, default=[])

    f4, f5, f6 = st.columns(3)
    available_sources = sorted({e.source for e in all_entries})
    sources = f4.multiselect("Fonte", options=available_sources, default=[])
    work_modes = f5.multiselect("Modalidade", options=["remote", "hybrid", "onsite", "unknown"], default=[])
    recs = f6.multiselect(
        "Recomendação",
        options=["strong_apply", "apply", "consider", "skip"],
        default=[],
    )

    filtered = store.list_jobs(
        min_score=float(min_score),
        sources=sources or None,
        work_modes=work_modes or None,
        recommendations=recs or None,  # type: ignore[arg-type]
        statuses=statuses or None,  # type: ignore[arg-type]
        query=search_query or None,
    )

    if not filtered:
        st.warning("Nenhuma vaga corresponde aos filtros selecionados.")
        return

    rows = [
        {
            "Score": _score_badge(e.final_score, bool(e.dealbreaker_flags)),
            "Recomendação": RECOMMENDATION_LABELS.get(e.recommendation, e.recommendation),
            "Cargo": e.title,
            "Empresa": e.company,
            "Modalidade": e.work_mode,
            "Fonte": ", ".join(e.merged_sources or [e.source]),
            "Status": e.status,
            "PDF": "✅" if e.pdf_path else "—",
            "Data": e.run_date,
        }
        for e in filtered
    ]
    st.dataframe(rows, use_container_width=True, hide_index=True)

    options_map = {
        f"[{e.final_score:.1f}] {e.title} @ {e.company} ({e.status}) — {e.job_id[:6]}": e
        for e in filtered
    }
    selected_label = st.selectbox("Selecione uma vaga para inspecionar detalhes:", list(options_map.keys()))
    st.divider()
    _render_job_details(ctx, store, options_map[selected_label])


def main() -> None:
    st.set_page_config(page_title="AI_Job_Hunter", page_icon="🎯", layout="wide")
    ctx = AppContext()
    store = IndexStore(ctx.index_path)

    _render_sidebar(ctx, store)

    tab_ranking, tab_run, tab_manual = st.tabs(
        ["📊 Ranking & Análises", "🚀 Executar Busca", "📝 Vaga Avulsa"]
    )
    with tab_ranking:
        _render_tab_ranking(ctx, store)
    with tab_run:
        _render_tab_run_search(ctx)
    with tab_manual:
        _render_tab_manual_job(ctx, store)


if __name__ == "__main__":
    main()
