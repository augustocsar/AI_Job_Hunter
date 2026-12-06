"""Estilos CSS e componentes visuais leves para o Dashboard Dark do AI_Job_Hunter."""

from __future__ import annotations

import html
from typing import Iterable

CUSTOM_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

html, body, [class*="css"] {
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
}

/* Remove poluição padrão do Streamlit */
#MainMenu { visibility: hidden; }
footer { visibility: hidden; }
[data-testid="stDeployButton"] { display: none; }
header[data-testid="stHeader"] {
    background: transparent;
}

.block-container {
    padding-top: 1.4rem !important;
    padding-bottom: 2.5rem !important;
    max-width: 1320px;
}

/* Sidebar limpa */
section[data-testid="stSidebar"] {
    background-color: #0E1420;
    border-right: 1px solid #1E293B;
}
section[data-testid="stSidebar"] .block-container {
    padding-top: 1.4rem !important;
}

/* Abas principais mais elegantes */
button[data-baseweb="tab"] {
    font-size: 0.92rem !important;
    font-weight: 500 !important;
    padding: 0.55rem 1rem !important;
    color: #9CA3AF !important;
}
button[data-baseweb="tab"][aria-selected="true"] {
    color: #F9FAFB !important;
    font-weight: 600 !important;
}

/* KPI Grid */
.kpi-grid {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 12px;
    margin: 0.25rem 0 1.1rem 0;
}
.kpi-card {
    background: #111827;
    border: 1px solid #1F2937;
    border-radius: 12px;
    padding: 14px 16px;
}
.kpi-label {
    font-size: 0.76rem;
    font-weight: 500;
    color: #9CA3AF;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    margin-bottom: 4px;
}
.kpi-value {
    font-size: 1.65rem;
    font-weight: 700;
    color: #F9FAFB;
    line-height: 1.15;
}
.kpi-sub {
    font-size: 0.75rem;
    color: #6B7280;
    margin-top: 3px;
}

/* Cards de conteúdo */
.surface-card {
    background: #111827;
    border: 1px solid #1F2937;
    border-radius: 14px;
    padding: 18px 20px;
    margin-bottom: 14px;
}

.job-hero {
    background: linear-gradient(135deg, #111827 0%, #151E31 100%);
    border: 1px solid #243045;
    border-radius: 14px;
    padding: 18px 22px;
    margin-bottom: 14px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 16px;
    flex-wrap: wrap;
}
.job-hero-title {
    font-size: 1.25rem;
    font-weight: 700;
    color: #F9FAFB;
    margin: 0 0 4px 0;
}
.job-hero-company {
    font-size: 0.94rem;
    color: #CBD5E1;
    margin: 0 0 10px 0;
}
.meta-row {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    align-items: center;
}
.meta-chip {
    display: inline-flex;
    align-items: center;
    padding: 3px 10px;
    border-radius: 999px;
    font-size: 0.76rem;
    font-weight: 500;
    background: #1E293B;
    color: #CBD5E1;
    border: 1px solid #2D3B52;
}

.score-ring {
    min-width: 96px;
    text-align: center;
    padding: 10px 14px;
    border-radius: 12px;
    border: 1px solid;
}
.score-ring-val {
    font-size: 1.65rem;
    font-weight: 700;
    line-height: 1.1;
}
.score-ring-lbl {
    font-size: 0.72rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    margin-top: 3px;
}

/* Barras de dimensão */
.dim-grid {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 10px;
    margin-bottom: 14px;
}
.dim-item {
    background: #111827;
    border: 1px solid #1F2937;
    border-radius: 10px;
    padding: 11px 13px;
}
.dim-top {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    margin-bottom: 7px;
}
.dim-name {
    font-size: 0.78rem;
    color: #9CA3AF;
    font-weight: 500;
}
.dim-score {
    font-size: 0.92rem;
    font-weight: 700;
    color: #F3F4F6;
}
.dim-track {
    width: 100%;
    height: 6px;
    background: #1F2937;
    border-radius: 999px;
    overflow: hidden;
}
.dim-fill {
    height: 100%;
    border-radius: 999px;
}

/* Pills de Skills */
.pills-wrap {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    margin: 6px 0 10px 0;
}
.pill {
    display: inline-block;
    padding: 3px 10px;
    border-radius: 999px;
    font-size: 0.78rem;
    font-weight: 500;
}
.pill-green {
    background: rgba(16, 185, 129, 0.14);
    color: #6EE7B7;
    border: 1px solid rgba(16, 185, 129, 0.30);
}
.pill-red {
    background: rgba(239, 68, 68, 0.14);
    color: #FCA5A5;
    border: 1px solid rgba(239, 68, 68, 0.30);
}
.pill-neutral {
    background: rgba(99, 102, 241, 0.14);
    color: #C7D2FE;
    border: 1px solid rgba(99, 102, 241, 0.28);
}

/* Status pills da sidebar */
.sidebar-brand {
    font-size: 1.25rem;
    font-weight: 700;
    color: #F9FAFB;
    letter-spacing: -0.02em;
    margin-bottom: 2px;
}
.sidebar-sub {
    font-size: 0.78rem;
    color: #6B7280;
    margin-bottom: 14px;
}
.sidebar-cv {
    background: #111827;
    border: 1px solid #1F2937;
    border-radius: 10px;
    padding: 10px 12px;
    margin-bottom: 14px;
}
.sidebar-cv-title {
    font-size: 0.72rem;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: #9CA3AF;
    margin-bottom: 4px;
}
.sidebar-cv-name {
    font-size: 0.85rem;
    font-weight: 600;
    color: #6EE7B7;
    word-break: break-word;
}
.cred-row {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 5px 0;
    font-size: 0.82rem;
    color: #D1D5DB;
    border-bottom: 1px solid #172033;
}
.cred-row:last-child { border-bottom: none; }
.dot-ok { color: #34D399; font-weight: 600; font-size: 0.76rem; }
.dot-warn { color: #FBBF24; font-weight: 600; font-size: 0.76rem; }

@media (max-width: 900px) {
    .kpi-grid, .dim-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
</style>
"""


def _esc(text: object) -> str:
    return html.escape(str(text or ""))


def _score_palette(score: float, blocked: bool = False) -> tuple[str, str, str]:
    """Retorna (cor_texto, cor_fundo, cor_borda) conforme faixa de score."""
    if blocked or score < 50:
        return "#F87171", "rgba(239, 68, 68, 0.12)", "rgba(239, 68, 68, 0.35)"
    if score >= 80:
        return "#34D399", "rgba(16, 185, 129, 0.14)", "rgba(16, 185, 129, 0.40)"
    if score >= 70:
        return "#818CF8", "rgba(99, 102, 241, 0.15)", "rgba(99, 102, 241, 0.42)"
    return "#FBBF24", "rgba(245, 158, 11, 0.12)", "rgba(245, 158, 11, 0.35)"


def render_kpi_cards_html(
    total: int,
    above_cut: int,
    with_pdf: int,
    applied: int,
    min_cut: float,
) -> str:
    return (
        '<div class="kpi-grid">'
        '<div class="kpi-card">'
        '<div class="kpi-label">Vagas Analisadas</div>'
        f'<div class="kpi-value">{total}</div>'
        '<div class="kpi-sub">Total deduplicado no índice</div>'
        '</div>'
        '<div class="kpi-card">'
        f'<div class="kpi-label">Compatíveis (&ge; {min_cut:.0f})</div>'
        f'<div class="kpi-value" style="color:#818CF8;">{above_cut}</div>'
        '<div class="kpi-sub">Passaram pelo funil rápido</div>'
        '</div>'
        '<div class="kpi-card">'
        '<div class="kpi-label">PDFs Prontos</div>'
        f'<div class="kpi-value" style="color:#34D399;">{with_pdf}</div>'
        '<div class="kpi-sub">Currículos ATS adaptados</div>'
        '</div>'
        '<div class="kpi-card">'
        '<div class="kpi-label">Aplicadas</div>'
        f'<div class="kpi-value" style="color:#FBBF24;">{applied}</div>'
        '<div class="kpi-sub">Em acompanhamento</div>'
        '</div>'
        '</div>'
    )


def render_job_hero_html(
    *,
    title: str,
    company: str,
    location: str | None,
    work_mode_label: str,
    source_label: str,
    language: str,
    score: float,
    recommendation_label: str,
    blocked: bool = False,
) -> str:
    fg, bg, border = _score_palette(score, blocked)
    raw_chips: list[str] = []
    if location:
        raw_chips.append(location.strip())
    raw_chips.extend([work_mode_label, source_label, f"Idioma: {language.upper()}"])

    chips: list[str] = []
    seen_lower: set[str] = set()
    for chip in raw_chips:
        key = chip.strip().lower()
        if key and key not in seen_lower:
            seen_lower.add(key)
            chips.append(chip.strip())

    chips_html = "".join(f'<span class="meta-chip">{_esc(c)}</span>' for c in chips)
    return (
        '<div class="job-hero">'
        '<div style="flex:1; min-width:240px;">'
        f'<div class="job-hero-title">{_esc(title)}</div>'
        f'<div class="job-hero-company">{_esc(company)}</div>'
        f'<div class="meta-row">{chips_html}</div>'
        '</div>'
        f'<div class="score-ring" style="color:{fg}; background:{bg}; border-color:{border};">'
        f'<div class="score-ring-val">{score:.1f}</div>'
        f'<div class="score-ring-lbl">{_esc(recommendation_label)}</div>'
        '</div>'
        '</div>'
    )


def render_dimension_bars_html(dims: list[tuple[str, float]]) -> str:
    items: list[str] = []
    for name, score in dims:
        fg, _, _ = _score_palette(score, False)
        pct = max(0.0, min(100.0, score))
        items.append(
            '<div class="dim-item">'
            '<div class="dim-top">'
            f'<span class="dim-name">{_esc(name)}</span>'
            f'<span class="dim-score" style="color:{fg};">{score:.0f}</span>'
            '</div>'
            '<div class="dim-track">'
            f'<div class="dim-fill" style="width:{pct:.0f}%; background:{fg};"></div>'
            '</div>'
            '</div>'
        )
    return f'<div class="dim-grid">{"".join(items)}</div>'


def render_skill_pills_html(skills: Iterable[str], variant: str = "neutral") -> str:
    cls = {
        "green": "pill-green",
        "red": "pill-red",
        "neutral": "pill-neutral",
    }.get(variant, "pill-neutral")
    items = [s for s in skills if s]
    if not items:
        return '<span style="color:#6B7280; font-size:0.84rem;">Nenhum item listado.</span>'
    pills = "".join(f'<span class="pill {cls}">{_esc(s)}</span>' for s in items)
    return f'<div class="pills-wrap">{pills}</div>'
