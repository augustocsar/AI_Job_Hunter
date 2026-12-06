"""Dashboard local em Streamlit — UI Dark minimalista e intuitiva."""

from __future__ import annotations

import json
import os
import threading
import traceback
from pathlib import Path

import pandas as pd
import streamlit as st
from streamlit.runtime.scriptrunner import add_script_run_ctx, get_script_run_ctx
import yaml

from ai_job_hunter.collectors.manual import build_manual_job
from ai_job_hunter.collectors.url_importer import fetch_job_from_url
from ai_job_hunter.config import AppContext
from ai_job_hunter.crew.flow import (
    generate_application_package_for_job,
    process_single_job,
    resolve_backend,
    run_job_hunter_flow,
)
from ai_job_hunter.dashboard.styles import (
    CUSTOM_CSS,
    render_dimension_bars_html,
    render_job_hero_html,
    render_kpi_cards_html,
    render_skill_pills_html,
)
from ai_job_hunter.models.application import ApplicationPackage
from ai_job_hunter.models.evaluation import JobEvaluation, JobIndexEntry, JobStatus
from ai_job_hunter.models.job import ParsedJob, WorkMode
from ai_job_hunter.models.profile import (
    AdzunaQuery,
    ApifyIndeedQuery,
    ApifyLinkedInQuery,
    ProfileConfig,
    SearchConfig,
)
from ai_job_hunter.profile.extractor import load_candidate_profile
from ai_job_hunter.storage.index_store import IndexStore

STATUS_OPTIONS: list[JobStatus] = ["nova", "salva", "aplicada", "entrevista", "descartada"]
STATUS_LABELS: dict[str, str] = {
    "nova": "Nova",
    "salva": "Salva",
    "aplicada": "Aplicada",
    "entrevista": "Entrevista",
    "descartada": "Descartada",
}
RECOMMENDATION_LABELS: dict[str, str] = {
    "strong_apply": "Forte",
    "apply": "Recomendada",
    "consider": "Avaliar",
    "skip": "Descartar",
}
SOURCE_LABELS: dict[str, str] = {
    "apify_linkedin": "LinkedIn",
    "apify_indeed": "Indeed",
    "adzuna": "Adzuna",
    "manual": "Manual",
    "dry_run": "Dry-Run",
}
MODE_LABELS: dict[str, str] = {
    "remote": "Remoto",
    "hybrid": "Híbrido",
    "onsite": "Presencial",
    "unknown": "Não inf.",
}


def _atomic_write_yaml(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(f"{path.suffix}.tmp")
    content = yaml.safe_dump(data, allow_unicode=True, sort_keys=False)
    tmp_path.write_text(content, encoding="utf-8")
    os.replace(tmp_path, path)


def _load_json_safe(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _format_sources(entry: JobIndexEntry) -> str:
    raw_list = entry.merged_sources or [entry.source]
    return " + ".join(SOURCE_LABELS.get(s, s) for s in raw_list)


def _render_sidebar(ctx: AppContext) -> None:
    st.sidebar.markdown(
        '<div class="sidebar-brand">AI_Job_Hunter</div>'
        '<div class="sidebar-sub">CrewAI Flows · Apify · Adzuna</div>',
        unsafe_allow_html=True,
    )

    resume_path = ctx.resolve_resume_path()
    if resume_path.exists():
        st.sidebar.markdown(
            f"""
            <div class="sidebar-cv">
              <div class="sidebar-cv-title">Currículo Ativo</div>
              <div class="sidebar-cv-name">{resume_path.name}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    else:
        st.sidebar.warning("Envie seu currículo na aba **Perfil**.")

    creds = ctx.env.credential_status()
    llm_ok = ctx.env.has_llm_key_for_model(ctx.env.llm_fast)
    fast_short = ctx.env.llm_fast.split("/")[-1]
    smart_short = ctx.env.llm_smart.split("/")[-1]

    st.sidebar.markdown(
        f"""
        <div class="sidebar-cv">
          <div class="sidebar-cv-title">Conexões (.env)</div>
          <div class="cred-row">
            <span>Triagem ({fast_short})</span>
            <span class="{'dot-ok' if llm_ok else 'dot-warn'}">{'● Ativo' if llm_ok else '○ Ausente'}</span>
          </div>
          <div class="cred-row">
            <span>Análise ({smart_short})</span>
            <span class="{'dot-ok' if llm_ok else 'dot-warn'}">{'● Ativo' if llm_ok else '○ Ausente'}</span>
          </div>
          <div class="cred-row">
            <span>Apify</span>
            <span class="{'dot-ok' if creds['apify'] else 'dot-warn'}">{'● Ativo' if creds['apify'] else '○ Ausente'}</span>
          </div>
          <div class="cred-row">
            <span>Adzuna</span>
            <span class="{'dot-ok' if creds['adzuna'] else 'dot-warn'}">{'● Ativo' if creds['adzuna'] else '○ Opcional'}</span>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.sidebar.caption(
        f"Corte automático de PDF: **{ctx.profile_config.scoring.min_score_to_apply:.0f}/100**"
    )


def _render_job_details(ctx: AppContext, store: IndexStore, entry: JobIndexEntry) -> None:
    job_dir = Path(entry.output_dir)
    parsed_data = _load_json_safe(job_dir / "parsed_job.json")
    eval_data = _load_json_safe(job_dir / "evaluation.json")
    pack_data = _load_json_safe(job_dir / "application_pack.json")

    parsed_job = ParsedJob.model_validate(parsed_data) if parsed_data else None
    evaluation = JobEvaluation.model_validate(eval_data) if eval_data else None
    package = ApplicationPackage.model_validate(pack_data) if pack_data else None

    st.markdown(
        render_job_hero_html(
            title=entry.title,
            company=entry.company,
            location=entry.location,
            work_mode_label=MODE_LABELS.get(entry.work_mode, entry.work_mode),
            source_label=_format_sources(entry),
            language=entry.detected_language or "en",
            score=entry.final_score,
            recommendation_label=RECOMMENDATION_LABELS.get(entry.recommendation, entry.recommendation),
            blocked=bool(entry.dealbreaker_flags),
        ),
        unsafe_allow_html=True,
    )

    # Barra de ações rápida logo abaixo do cabeçalho
    pdf_file = Path(entry.pdf_path) if entry.pdf_path else (job_dir / "tailored_resume.pdf")
    md_resume_file = job_dir / "tailored_resume.md"

    act1, act2, act3, act4 = st.columns([1.4, 1.1, 1.3, 1.4])
    with act1:
        if pdf_file.exists():
            st.download_button(
                "📄 Baixar Currículo PDF",
                data=pdf_file.read_bytes(),
                file_name=f"CV_{entry.company}_{entry.title}.pdf".replace(" ", "_"),
                mime="application/pdf",
                type="primary",
                use_container_width=True,
                key=f"hero_pdf_{entry.job_id}",
            )
        else:
            if st.button(
                "✨ Gerar Pacote e PDF",
                type="primary",
                use_container_width=True,
                key=f"hero_gen_{entry.job_id}",
            ):
                try:
                    profile, _ = load_candidate_profile(
                        resume_path=ctx.resolve_resume_path(),
                        cache_path=ctx.resume_cache_path,
                        env=ctx.env,
                        use_llm=True,
                    )
                    backend = resolve_backend(ctx, mock_llm=False)
                    with st.spinner("Gerando currículo adaptado, carta e PDF ATS..."):
                        generate_application_package_for_job(
                            ctx=ctx,
                            job_id=entry.job_id,
                            profile=profile,
                            index_store=store,
                            backend=backend,
                        )
                    st.toast("Pacote e PDF gerados com sucesso!")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Erro ao gerar pacote: {exc}")

    with act2:
        if entry.url:
            st.link_button("🔗 Abrir Vaga", entry.url, use_container_width=True)
        else:
            st.button("Sem link", disabled=True, use_container_width=True, key=f"nolink_{entry.job_id}")

    with act3:
        if md_resume_file.exists():
            st.download_button(
                "📝 Baixar CV (.md)",
                data=md_resume_file.read_text(encoding="utf-8"),
                file_name=f"CV_{entry.company}_{entry.title}.md".replace(" ", "_"),
                mime="text/markdown",
                use_container_width=True,
                key=f"hero_md_{entry.job_id}",
            )

    with act4:
        current_idx = STATUS_OPTIONS.index(entry.status) if entry.status in STATUS_OPTIONS else 0
        new_status = st.selectbox(
            "Status",
            options=STATUS_OPTIONS,
            format_func=lambda s: f"Status: {STATUS_LABELS.get(s, s)}",
            index=current_idx,
            label_visibility="collapsed",
            key=f"status_{entry.job_id}",
        )
        if new_status != entry.status:
            store.update_status(entry.job_id, new_status)
            st.toast(f"Status atualizado para {STATUS_LABELS[new_status]}")
            st.rerun()

    if evaluation is None:
        st.warning("Arquivo evaluation.json não encontrado para esta vaga.")
        return

    mr = evaluation.match_result
    ca = evaluation.career_analysis
    dims = mr.dimensions

    if mr.dealbreaker_flags:
        st.error("**Dealbreakers acionados:**\n" + "\n".join(f"- {f}" for f in mr.dealbreaker_flags))

    st.markdown(
        render_dimension_bars_html(
            [
                ("Stack Técnica", dims.technical_stack_score),
                ("Senioridade", dims.seniority_experience_score),
                ("Domínio", dims.domain_responsibilities_score),
                ("Idioma & Modo", dims.language_culture_mode_score),
            ]
        ),
        unsafe_allow_html=True,
    )

    tab_an, tab_pack, tab_cv = st.tabs(
        ["Resumo & Análise (PT-BR)", "Carta & LinkedIn", "Currículo Adaptado"]
    )

    with tab_an:
        if parsed_job and parsed_job.summary_pt:
            st.markdown(f"**Sobre a vaga:** {parsed_job.summary_pt}")
        st.markdown(f"**Parecer:** {ca.executive_summary}")

        sk1, sk2 = st.columns(2)
        with sk1:
            st.markdown("**Skills que você atende**")
            st.markdown(render_skill_pills_html(dims.matched_skills, "green"), unsafe_allow_html=True)
        with sk2:
            st.markdown("**Requisitos faltantes (Gaps)**")
            st.markdown(
                render_skill_pills_html(dims.missing_required_skills, "red"),
                unsafe_allow_html=True,
            )

        c_str, c_gap = st.columns(2)
        with c_str:
            st.markdown("**Pontos Fortes**")
            for item in ca.strengths:
                st.markdown(f"- {item}")
        with c_gap:
            st.markdown("**Riscos & Pontos de Atenção**")
            for item in ca.gaps_and_risks:
                st.markdown(f"- {item}")

        if ca.mitigation_tips:
            st.markdown("**Como se posicionar / Mitigar gaps**")
            for tip in ca.mitigation_tips:
                st.markdown(f"- {tip}")

        with st.expander("Justificativa detalhada por dimensão"):
            st.markdown(
                f"- **Stack Técnica ({dims.technical_stack_score:.0f}):** {dims.technical_stack_reason}\n"
                f"- **Senioridade ({dims.seniority_experience_score:.0f}):** {dims.seniority_experience_reason}\n"
                f"- **Domínio ({dims.domain_responsibilities_score:.0f}):** {dims.domain_responsibilities_reason}\n"
                f"- **Idioma/Modo ({dims.language_culture_mode_score:.0f}):** {dims.language_culture_mode_reason}\n"
                f"- **Veredito:** {ca.verdict_rationale}"
            )

    with tab_pack:
        if package is not None:
            st.markdown("**Palavras-chave ATS prioritárias**")
            st.markdown(
                render_skill_pills_html(package.ats_keywords_to_highlight, "neutral"),
                unsafe_allow_html=True,
            )
            st.markdown("**Mensagem curta para Recrutador (LinkedIn)**")
            st.code(package.linkedin_recruiter_message, language=None)

            st.markdown("**Carta de Apresentação (Cover Letter)**")
            st.code(package.cover_letter, language=None)

            if package.resume_adjustments:
                with st.expander(f"Ajustes sugeridos no currículo ({len(package.resume_adjustments)})"):
                    for adj in package.resume_adjustments:
                        st.markdown(
                            f"- **{adj.section}:** _{adj.original_focus}_ → **{adj.suggested_rewrite}**\n"
                            f"  <span style='color:#9CA3AF;font-size:0.85rem;'>Motivo: {adj.reason}</span>",
                            unsafe_allow_html=True,
                        )
        else:
            st.info(
                "Pacote ainda não gerado para esta vaga. Clique em **✨ Gerar Pacote e PDF** no topo do card se quiser prepará-lo agora."
            )

    with tab_cv:
        if md_resume_file.exists():
            st.markdown(md_resume_file.read_text(encoding="utf-8"))
        else:
            st.info("Currículo adaptado ainda não gerado para esta vaga.")


def _render_tab_ranking(ctx: AppContext, store: IndexStore) -> None:
    all_entries = store.all_entries()
    min_cut = ctx.profile_config.scoring.min_score_to_apply

    st.markdown(
        render_kpi_cards_html(
            total=len(all_entries),
            above_cut=sum(1 for e in all_entries if e.final_score >= min_cut and not e.dealbreaker_flags),
            with_pdf=sum(1 for e in all_entries if e.has_application_pack),
            applied=sum(1 for e in all_entries if e.status == "aplicada"),
            min_cut=min_cut,
        ),
        unsafe_allow_html=True,
    )

    if not all_entries:
        st.info(
            "Nenhuma vaga analisada ainda. Envie seu currículo em **Perfil** e rode sua primeira busca em **Buscar Vagas**."
        )
        return

    # Barra compacta de filtro rápido (sem poluir a tela)
    fcol1, fcol2 = st.columns([2.2, 1.3])
    with fcol1:
        quick_filter = st.segmented_control(
            "Filtro rápido",
            options=["Todas", "Com PDF", f"Score >= {min_cut:.0f}", "Remoto", "Aplicadas"],
            default="Todas",
            label_visibility="collapsed",
        ) or "Todas"
    with fcol2:
        search_query = st.text_input(
            "Buscar",
            placeholder="Filtrar por cargo ou empresa...",
            label_visibility="collapsed",
        )

    # Filtros avançados recolhidos por padrão
    with st.expander("Mais filtros"):
        ac1, ac2, ac3, ac4 = st.columns(4)
        min_score = ac1.slider("Score mínimo", 0, 100, 0)
        statuses = ac2.multiselect(
            "Status",
            options=STATUS_OPTIONS,
            format_func=lambda s: STATUS_LABELS.get(s, s),
            default=[],
        )
        available_sources = sorted({e.source for e in all_entries})
        sources = ac3.multiselect(
            "Fonte",
            options=available_sources,
            format_func=lambda s: SOURCE_LABELS.get(s, s),
            default=[],
        )
        work_modes = ac4.multiselect(
            "Modalidade",
            options=["remote", "hybrid", "onsite", "unknown"],
            format_func=lambda m: MODE_LABELS.get(m, m),
            default=[],
        )

    eff_min_score = float(min_score)
    eff_modes = list(work_modes) if work_modes else None
    eff_statuses = list(statuses) if statuses else None

    if quick_filter == f"Score >= {min_cut:.0f}":
        eff_min_score = max(eff_min_score, min_cut)
    elif quick_filter == "Remoto":
        eff_modes = ["remote"]
    elif quick_filter == "Aplicadas":
        eff_statuses = ["aplicada"]

    filtered = store.list_jobs(
        min_score=eff_min_score,
        sources=sources or None,
        work_modes=eff_modes,
        statuses=eff_statuses,  # type: ignore[arg-type]
        query=search_query or None,
    )
    if quick_filter == "Com PDF":
        filtered = [e for e in filtered if e.has_application_pack]

    if not filtered:
        st.warning("Nenhuma vaga corresponde ao filtro selecionado.")
        return

    df = pd.DataFrame(
        [
            {
                "Score": round(e.final_score, 1),
                "Cargo": e.title,
                "Empresa": e.company,
                "Modalidade": MODE_LABELS.get(e.work_mode, e.work_mode),
                "Fonte": _format_sources(e),
                "Status": STATUS_LABELS.get(e.status, e.status),
                "PDF": "Pronto" if e.has_application_pack else "—",
            }
            for e in filtered
        ]
    )

    st.caption(f"Mostrando **{len(filtered)}** vaga(s) — clique em qualquer linha para abrir a análise abaixo.")
    selection = st.dataframe(
        df,
        use_container_width=True,
        hide_index=True,
        on_select="rerun",
        selection_mode="single-cell",
        key="jobs_ranking_table",
        height=min(390, 42 + len(filtered) * 35),
        column_config={
            "Score": st.column_config.ProgressColumn(
                "Score",
                format="%.1f",
                min_value=0.0,
                max_value=100.0,
                width="small",
            ),
            "Cargo": st.column_config.TextColumn("Cargo", width="large"),
            "Empresa": st.column_config.TextColumn("Empresa", width="medium"),
            "Modalidade": st.column_config.TextColumn("Modalidade", width="small"),
            "Fonte": st.column_config.TextColumn("Fonte", width="small"),
            "Status": st.column_config.TextColumn("Status", width="small"),
            "PDF": st.column_config.TextColumn("PDF", width="small"),
        },
    )

    selected_cells = selection.selection.cells if selection and selection.selection else []
    selected_rows = selection.selection.rows if selection and selection.selection else []

    if selected_cells:
        row_idx = selected_cells[0][0]
        if 0 <= row_idx < len(filtered):
            st.session_state["selected_job_id"] = filtered[row_idx].job_id
    elif selected_rows:
        row_idx = selected_rows[0]
        if 0 <= row_idx < len(filtered):
            st.session_state["selected_job_id"] = filtered[row_idx].job_id

    saved_id = st.session_state.get("selected_job_id")
    selected_entry = next((e for e in filtered if e.job_id == saved_id), filtered[0])

    st.markdown("<div style='height:8px;'></div>", unsafe_allow_html=True)
    _render_job_details(ctx, store, selected_entry)


def _render_tab_run_search(ctx: AppContext) -> None:
    st.markdown("### Buscar & Analisar Vagas")
    st.caption(
        "Triagem rápida em paralelo (3x): vagas fora do seu perfil são descartadas logo após o Matcher."
    )

    if not ctx.resolve_resume_path().exists():
        st.warning("Envie seu currículo primeiro na aba **Perfil & Configurações**.")

    creds = ctx.env.credential_status()
    c1, c2, c3 = st.columns(3)
    use_linkedin = c1.toggle(
        "LinkedIn (Apify)",
        value=ctx.search_config.sources.apify_linkedin.enabled and creds["apify"],
    )
    use_indeed = c2.toggle(
        "Indeed (Apify)",
        value=ctx.search_config.sources.apify_indeed.enabled and creds["apify"],
    )
    use_adzuna = c3.toggle(
        "Adzuna (API Oficial)",
        value=ctx.search_config.sources.adzuna.enabled and creds["adzuna"],
    )

    p1, p2 = st.columns(2)
    limit = p1.slider(
        "Máximo de vagas por fonte",
        min_value=1,
        max_value=30,
        value=min(15, ctx.search_config.defaults.max_jobs_per_source),
    )
    min_score = p2.slider(
        "Score mínimo para gerar análise completa + PDF",
        min_value=0,
        max_value=100,
        value=int(ctx.profile_config.scoring.min_score_to_apply),
    )

    with st.expander("Opções avançadas (testes / reprocessamento)"):
        a1, a2, a3 = st.columns(3)
        use_dry_run = a1.checkbox("Modo Dry-Run (dados mockados)", value=False)
        mock_llm = a2.checkbox("Simular IA offline (--mock-llm)", value=False)
        force_reprocess = a3.checkbox("Reanalisar vagas já vistas", value=False)

    if st.button("🚀 Iniciar Busca", type="primary"):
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
            st.error("Ative ao menos uma fonte de busca.")
            return

        progress_bar = st.progress(0.0)
        status_placeholder = st.empty()
        logs: list[str] = []
        st_ctx = get_script_run_ctx()

        def _on_progress(message: str, current: int, total: int) -> None:
            logs.append(message)
            try:
                if st_ctx is not None:
                    add_script_run_ctx(threading.current_thread(), st_ctx)
                status_placeholder.info(message)
                ratio = (current / total) if total > 0 else 0.0
                progress_bar.progress(min(1.0, max(0.0, ratio)))
            except Exception:
                pass

        try:
            report = run_job_hunter_flow(
                ctx=ctx,
                selected_sources=selected,
                limit_per_source=limit,
                min_score_override=float(min_score),
                dry_run=use_dry_run,
                force=force_reprocess,
                mock_llm=mock_llm,
                on_progress=_on_progress,
            )
        except Exception as exc:
            st.error(f"Falha ao executar pipeline: {exc}")
            with st.expander("Detalhes técnicos do erro"):
                st.code(traceback.format_exc())
            return

        st.success(
            f"Concluído! **{report.processed_count}** analisadas · "
            f"**{report.packages_generated_count}** PDFs gerados · "
            f"**{report.duplicates_removed_in_batch}** duplicatas removidas · "
            f"**{report.skipped_already_seen}** já vistas puladas."
        )
        if report.source_errors:
            for src, err in report.source_errors.items():
                st.warning(f"{SOURCE_LABELS.get(src, src)}: {err}")
        if report.job_errors:
            for label, err in report.job_errors.items():
                st.error(f"{label}: {err}")
        with st.expander("Ver logs da rodada"):
            st.text("\n".join(logs))


def _render_tab_manual_job(ctx: AppContext, store: IndexStore) -> None:
    st.markdown("### Analisar Vaga Avulsa")
    st.caption(
        "Cole o link da vaga para tentar preencher os campos automaticamente, "
        "ou preencha/cole a descrição direto abaixo."
    )

    # Inicializa estado dos campos do formulário
    st.session_state.setdefault("manual_url_input", "")
    st.session_state.setdefault("manual_title", "")
    st.session_state.setdefault("manual_company", "")
    st.session_state.setdefault("manual_location", "")
    st.session_state.setdefault("manual_work_mode", "unknown")
    st.session_state.setdefault("manual_url", "")
    st.session_state.setdefault("manual_description", "")

    ucol1, ucol2 = st.columns([3.2, 1.1])
    with ucol1:
        import_url = st.text_input(
            "Link da vaga para importar",
            placeholder="https://empresa.inhire.app/vagas/... ou LinkedIn / Greenhouse / Lever",
            label_visibility="collapsed",
            key="manual_url_input",
        )
    with ucol2:
        if st.button("📥 Carregar do Link", use_container_width=True):
            if not import_url.strip():
                st.warning("Cole o link da vaga primeiro.")
            else:
                try:
                    with st.spinner("Lendo dados públicos da página..."):
                        draft = fetch_job_from_url(import_url)
                    st.session_state["manual_title"] = draft.title
                    st.session_state["manual_company"] = draft.company
                    st.session_state["manual_location"] = draft.location
                    st.session_state["manual_work_mode"] = draft.work_mode
                    st.session_state["manual_url"] = draft.url
                    if draft.description:
                        st.session_state["manual_description"] = draft.description
                    st.session_state["manual_import_warning"] = draft.warning
                    st.session_state["manual_import_partial"] = draft.partial
                    st.rerun()
                except Exception as exc:
                    st.error(f"Não foi possível carregar o link: {exc}")

    if st.session_state.get("manual_import_warning"):
        st.warning(st.session_state["manual_import_warning"])
    elif st.session_state.get("manual_import_partial") is False and st.session_state.get("manual_url"):
        st.success("Dados carregados do link! Revise abaixo e clique em **Analisar Vaga**.")

    mode_options = ["unknown", "remote", "hybrid", "onsite"]
    if st.session_state["manual_work_mode"] not in mode_options:
        st.session_state["manual_work_mode"] = "unknown"

    with st.form("manual_job_form"):
        col1, col2 = st.columns(2)
        title = col1.text_input("Título da vaga *", key="manual_title")
        company = col2.text_input("Empresa *", key="manual_company")

        col3, col4, col5 = st.columns(3)
        location = col3.text_input(
            "Localização",
            placeholder="Ex.: Remoto / São Paulo",
            key="manual_location",
        )
        work_mode = col4.selectbox(
            "Modalidade",
            options=mode_options,
            format_func=lambda m: MODE_LABELS.get(m, m),
            key="manual_work_mode",
        )
        url = col5.text_input("Link da vaga (opcional)", key="manual_url")

        description = st.text_area("Descrição completa da vaga *", height=220, key="manual_description")
        force_pack = st.checkbox("Gerar currículo PDF mesmo abaixo do score mínimo", value=False)
        submitted = st.form_submit_button("Analisar Vaga", type="primary")

    if submitted:
        if not title.strip() or not company.strip() or not description.strip():
            st.error("Preencha título, empresa e descrição da vaga.")
            return
        try:
            profile, _ = load_candidate_profile(
                resume_path=ctx.resolve_resume_path(),
                cache_path=ctx.resume_cache_path,
                env=ctx.env,
                use_llm=True,
            )
            backend = resolve_backend(ctx, mock_llm=False)
            typed_mode: WorkMode = work_mode  # type: ignore[assignment]
            raw_job = build_manual_job(
                title=title,
                company=company,
                description=description,
                url=url or None,
                location=location or None,
                work_mode=typed_mode,
            )
            with st.spinner("Avaliando aderência e preparando materiais..."):
                outcome = process_single_job(
                    ctx=ctx,
                    raw_job=raw_job,
                    profile=profile,
                    index_store=store,
                    backend=backend,
                    force_pack=force_pack,
                )
        except Exception as exc:
            st.error(f"Erro ao analisar vaga: {exc}")
            return

        st.success(f"Análise salva! Score: **{outcome.evaluation.match_result.final_score:.1f}/100**")
        _render_job_details(ctx, store, outcome.index_entry)


def _render_tab_settings(ctx: AppContext) -> None:
    st.markdown("### Perfil, Currículo & Busca")

    # 1. Currículo + prévia do que foi extraído
    col_up, col_prev = st.columns([1, 1.3])
    with col_up:
        st.markdown("**Seu Currículo (PDF, DOCX ou MD)**")
        uploaded_cv = st.file_uploader(
            "Trocar ou enviar currículo",
            type=["pdf", "docx", "md", "txt"],
            label_visibility="collapsed",
        )
        if uploaded_cv is not None and st.button("Salvar Currículo", type="primary"):
            ctx.data_dir.mkdir(parents=True, exist_ok=True)
            safe_name = Path(uploaded_cv.name).name
            (ctx.data_dir / safe_name).write_bytes(uploaded_cv.getbuffer())
            rel_path = f"data/{safe_name}"
            updated_profile = ctx.profile_config.model_copy(update={"resume_path": rel_path})
            _atomic_write_yaml(ctx.root_dir / "config" / "profile.yaml", updated_profile.model_dump(mode="json"))
            st.toast(f"Currículo '{safe_name}' ativado!")
            st.rerun()

    with col_prev:
        cache_data = _load_json_safe(ctx.resume_cache_path)
        if cache_data:
            cached_profile = next(iter(cache_data.values()))
            st.markdown(f"**Perfil lido do PDF:** `{cached_profile.get('full_name', 'Candidato')}`")
            skills = cached_profile.get("skills", [])[:16]
            st.markdown(render_skill_pills_html(skills, "neutral"), unsafe_allow_html=True)
        else:
            st.caption("O resumo estruturado do seu currículo aparecerá aqui após a primeira execução.")

    st.divider()

    # 2. Preferências & Busca em dois blocos limpos
    col_pref, col_search = st.columns(2)

    with col_pref:
        st.markdown("**Preferências & Bloqueios**")
        prefs = ctx.profile_config.preferences
        scoring = ctx.profile_config.scoring
        with st.form("profile_settings_form"):
            target_roles_text = st.text_area(
                "Cargos desejados (1 por linha)",
                value="\n".join(prefs.target_roles),
                height=95,
            )
            excluded_kw_text = st.text_area(
                "Palavras bloqueadas / Dealbreakers (1 por linha)",
                value="\n".join(prefs.excluded_keywords),
                height=95,
            )
            allowed_modes = st.multiselect(
                "Modalidades aceitas",
                options=["remote", "hybrid", "onsite"],
                format_func=lambda m: MODE_LABELS.get(m, m),
                default=[m for m in prefs.allowed_work_modes if m in {"remote", "hybrid", "onsite"}],
            )
            min_score_apply = st.slider(
                "Score mínimo (corte do funil)",
                0,
                100,
                int(scoring.min_score_to_apply),
            )
            with st.expander("Ajustar pesos e salário mínimo"):
                min_salary = st.number_input(
                    "Salário mínimo mensal BRL (0 = sem filtro)",
                    0.0,
                    step=500.0,
                    value=float(prefs.min_salary_monthly_brl or 0.0),
                )
                wc1, wc2 = st.columns(2)
                w_tech = wc1.number_input("Stack", 0.0, 1.0, float(scoring.weights.technical_stack), 0.05)
                w_sen = wc2.number_input("Senioridade", 0.0, 1.0, float(scoring.weights.seniority_experience), 0.05)
                wc3, wc4 = st.columns(2)
                w_dom = wc3.number_input("Domínio", 0.0, 1.0, float(scoring.weights.domain_responsibilities), 0.05)
                w_lang = wc4.number_input("Idioma/Modo", 0.0, 1.0, float(scoring.weights.language_culture_mode), 0.05)
                deal_policy = st.selectbox(
                    "Política de Dealbreaker",
                    options=["penalize_and_block", "skip_before_llm"],
                    index=["penalize_and_block", "skip_before_llm"].index(scoring.dealbreaker_policy),
                )
                deal_penalty = st.slider("Penalidade (pontos)", 0, 100, int(scoring.dealbreaker_penalty))

            if st.form_submit_button("Salvar Preferências", type="primary"):
                new_profile = ProfileConfig.model_validate(
                    {
                        "resume_path": ctx.profile_config.resume_path,
                        "preferences": {
                            "target_roles": [x.strip() for x in target_roles_text.splitlines() if x.strip()],
                            "allowed_work_modes": allowed_modes or ["remote", "hybrid"],
                            "min_salary_monthly_brl": min_salary if min_salary > 0 else None,
                            "languages": prefs.languages,
                            "excluded_keywords": [x.strip() for x in excluded_kw_text.splitlines() if x.strip()],
                        },
                        "scoring": {
                            "min_score_to_apply": float(min_score_apply),
                            "weights": {
                                "technical_stack": w_tech,
                                "seniority_experience": w_sen,
                                "domain_responsibilities": w_dom,
                                "language_culture_mode": w_lang,
                            },
                            "dealbreaker_policy": deal_policy,
                            "dealbreaker_penalty": float(deal_penalty),
                        },
                    }
                )
                _atomic_write_yaml(ctx.root_dir / "config" / "profile.yaml", new_profile.model_dump(mode="json"))
                st.toast("Preferências salvas!")
                st.rerun()

    with col_search:
        st.markdown("**Fontes & Palavras-chave da Busca**")
        sc = ctx.search_config
        li_q = sc.sources.apify_linkedin.queries[0] if sc.sources.apify_linkedin.queries else ApifyLinkedInQuery(keywords="AI Engineer OR Python")
        ind_q = sc.sources.apify_indeed.queries[0] if sc.sources.apify_indeed.queries else ApifyIndeedQuery(keywords="Python AI Engineer")
        adz_q = sc.sources.adzuna.queries[0] if sc.sources.adzuna.queries else AdzunaQuery(what="python ai engineer")

        with st.form("search_settings_form"):
            li_keywords = st.text_input("LinkedIn — Keywords", value=li_q.keywords)
            lc1, lc2 = st.columns([2, 1])
            li_location = lc1.text_input("LinkedIn — Localização", value=li_q.location)
            li_remote = lc2.checkbox("Só Remoto", value=li_q.remote_only)

            ind_keywords = st.text_input("Indeed — Keywords", value=ind_q.keywords)
            ic1, ic2 = st.columns([1, 2])
            ind_country = ic1.text_input("País", value=ind_q.country)
            ind_location = ic2.text_input("Indeed — Localização", value=ind_q.location)

            adz_what = st.text_input("Adzuna — Busca", value=adz_q.what)
            ac1, ac2 = st.columns([1, 2])
            adz_country = ac1.text_input("País Adzuna", value=sc.sources.adzuna.country)
            adz_where = ac2.text_input("Adzuna — Onde (opcional)", value=adz_q.where)

            with st.expander("Configurações avançadas dos Actors"):
                default_limit = st.number_input("Limite padrão por fonte", 1, 100, int(sc.defaults.max_jobs_per_source))
                posted_days = st.number_input("Últimos X dias", 1, 30, int(sc.defaults.posted_within_days))
                li_actor = st.text_input("Actor ID LinkedIn", value=sc.sources.apify_linkedin.actor_id)
                ind_actor = st.text_input("Actor ID Indeed", value=sc.sources.apify_indeed.actor_id)

            if st.form_submit_button("Salvar Busca", type="primary"):
                new_search = SearchConfig.model_validate(
                    {
                        "defaults": {
                            "max_jobs_per_source": int(default_limit),
                            "posted_within_days": int(posted_days),
                        },
                        "sources": {
                            "apify_linkedin": {
                                "enabled": sc.sources.apify_linkedin.enabled,
                                "actor_id": li_actor.strip(),
                                "timeout_secs": sc.sources.apify_linkedin.timeout_secs,
                                "max_items": int(default_limit),
                                "queries": [
                                    {
                                        "keywords": li_keywords.strip(),
                                        "location": li_location.strip(),
                                        "remote_only": li_remote,
                                    }
                                ],
                            },
                            "apify_indeed": {
                                "enabled": sc.sources.apify_indeed.enabled,
                                "actor_id": ind_actor.strip(),
                                "timeout_secs": sc.sources.apify_indeed.timeout_secs,
                                "max_items": int(default_limit),
                                "queries": [
                                    {
                                        "keywords": ind_keywords.strip(),
                                        "country": ind_country.strip(),
                                        "location": ind_location.strip(),
                                    }
                                ],
                            },
                            "adzuna": {
                                "enabled": sc.sources.adzuna.enabled,
                                "country": adz_country.strip().lower(),
                                "max_days_old": int(posted_days),
                                "max_items": int(default_limit),
                                "queries": [
                                    {
                                        "what": adz_what.strip(),
                                        "where": adz_where.strip(),
                                    }
                                ],
                            },
                        },
                    }
                )
                _atomic_write_yaml(ctx.root_dir / "config" / "search.yaml", new_search.model_dump(mode="json"))
                st.toast("Configurações de busca salvas!")
                st.rerun()


def main() -> None:
    st.set_page_config(page_title="AI_Job_Hunter", page_icon="🎯", layout="wide")
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)

    ctx = AppContext()
    store = IndexStore(ctx.index_path)

    _render_sidebar(ctx)

    tab_ranking, tab_run, tab_manual, tab_settings = st.tabs(
        ["Vagas", "Buscar Vagas", "Vaga Avulsa", "Perfil & Configurações"]
    )
    with tab_ranking:
        _render_tab_ranking(ctx, store)
    with tab_run:
        _render_tab_run_search(ctx)
    with tab_manual:
        _render_tab_manual_job(ctx, store)
    with tab_settings:
        _render_tab_settings(ctx)


if __name__ == "__main__":
    main()
