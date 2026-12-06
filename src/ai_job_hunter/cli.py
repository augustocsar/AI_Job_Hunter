"""Interface de linha de comando (CLI) do AI_Job_Hunter com Typer + Rich."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.table import Table

from ai_job_hunter.collectors.manual import build_manual_job
from ai_job_hunter.config import AppContext
from ai_job_hunter.crew.flow import (
    process_single_job,
    resolve_backend,
    run_job_hunter_flow,
)
from ai_job_hunter.models.evaluation import JobStatus
from ai_job_hunter.models.job import WorkMode
from ai_job_hunter.profile.extractor import load_candidate_profile
from ai_job_hunter.storage.index_store import IndexStore

app = typer.Typer(
    name="ai-job-hunter",
    help="Assistente multi-agente para busca, qualificação e preparação de candidaturas.",
    no_args_is_help=True,
)
console = Console()


def _score_color(score: float) -> str:
    if score >= 80:
        return "green"
    if score >= 70:
        return "cyan"
    if score >= 50:
        return "yellow"
    return "red"


@app.command()
def run(
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Usa fixtures/sample_jobs.json sem chamar Apify ou Adzuna."
    ),
    source: Optional[list[str]] = typer.Option(
        None,
        "--source",
        help="Fonte(s) específica(s): apify_linkedin, apify_indeed, adzuna, dry_run.",
    ),
    limit: Optional[int] = typer.Option(
        None, "--limit", min=1, help="Limite máximo de vagas por fonte."
    ),
    min_score: Optional[float] = typer.Option(
        None, "--min-score", min=0.0, max=100.0, help="Score mínimo para acionar Application Assistant."
    ),
    force: bool = typer.Option(
        False, "--force", help="Reprocessa vagas mesmo se já estiverem em data/jobs_index.json."
    ),
    mock_llm: bool = typer.Option(
        False, "--mock-llm", help="Usa backend simulado offline sem consumir tokens de LLM."
    ),
    resume: Optional[Path] = typer.Option(
        None, "--resume", help="Caminho alternativo para o currículo (PDF, DOCX, MD ou TXT)."
    ),
) -> None:
    """Executa coleta nas fontes habilitadas e processa vagas novas via CrewAI Flow."""
    ctx = AppContext()

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        task_id = progress.add_task("Iniciando AI_Job_Hunter...", total=None)

        def _on_progress(message: str, current: int, total: int) -> None:
            progress.update(task_id, description=message)

        try:
            report = run_job_hunter_flow(
                ctx=ctx,
                selected_sources=source,
                limit_per_source=limit,
                min_score_override=min_score,
                dry_run=dry_run,
                force=force,
                mock_llm=mock_llm,
                resume_path_override=resume,
                on_progress=_on_progress,
            )
        except Exception as exc:
            console.print(f"[bold red]Erro na execução:[/bold red] {exc}")
            raise typer.Exit(code=1) from exc

    console.print(
        Panel.fit(
            f"[bold]Rodada {report.run_date} concluída[/bold]\n"
            f"Coletadas (brutas): {report.total_raw_collected} | "
            f"Duplicatas no lote: {report.duplicates_removed_in_batch} | "
            f"Já vistas (puladas): {report.skipped_already_seen}\n"
            f"Processadas: {report.processed_count} | "
            f"Recomendadas: {report.recommended_count} | "
            f"Pacotes + PDF: {report.packages_generated_count}\n"
            f"Resumo: [cyan]{report.summary_path}[/cyan]",
            title="AI_Job_Hunter",
        )
    )

    if report.source_errors:
        for src, err in report.source_errors.items():
            console.print(f"[yellow]Aviso na fonte {src}:[/yellow] {err}")
    if report.job_errors:
        for label, err in report.job_errors.items():
            console.print(f"[red]Erro na vaga {label}:[/red] {err}")

    if report.entries:
        table = Table(title="Ranking da Rodada")
        table.add_column("Score", justify="right")
        table.add_column("Recomendação")
        table.add_column("Cargo")
        table.add_column("Empresa")
        table.add_column("Modalidade")
        table.add_column("PDF")
        for entry in report.entries:
            color = _score_color(entry.final_score)
            table.add_row(
                f"[{color}]{entry.final_score:.1f}[/{color}]",
                entry.recommendation,
                entry.title,
                entry.company,
                entry.work_mode,
                "Sim" if entry.pdf_path else "Não",
            )
        console.print(table)


@app.command("analyze-text")
def analyze_text(
    title: str = typer.Option(..., "--title", help="Título da vaga."),
    company: str = typer.Option(..., "--company", help="Nome da empresa."),
    file: Optional[Path] = typer.Option(
        None, "--file", help="Arquivo de texto/Markdown contendo a descrição da vaga."
    ),
    text: Optional[str] = typer.Option(
        None, "--text", help="Descrição da vaga passada diretamente por argumento."
    ),
    url: Optional[str] = typer.Option(None, "--url", help="URL opcional da vaga."),
    location: Optional[str] = typer.Option(None, "--location", help="Localização opcional."),
    work_mode: Optional[str] = typer.Option(
        None, "--work-mode", help="Modalidade opcional: remote, hybrid, onsite, unknown."
    ),
    force_pack: bool = typer.Option(
        False, "--force-pack", help="Gera pacote + PDF mesmo se ficar abaixo do score mínimo."
    ),
    mock_llm: bool = typer.Option(
        False, "--mock-llm", help="Usa backend simulado offline sem consumir tokens de LLM."
    ),
    resume: Optional[Path] = typer.Option(
        None, "--resume", help="Caminho alternativo para o currículo."
    ),
) -> None:
    """Analisa uma vaga avulsa colada via arquivo ou texto."""
    description = ""
    if file is not None:
        if not file.exists():
            console.print(f"[bold red]Arquivo não encontrado:[/bold red] {file}")
            raise typer.Exit(code=1)
        description = file.read_text(encoding="utf-8")
    elif text:
        description = text
    elif not sys.stdin.isatty():
        description = sys.stdin.read()

    if not description.strip():
        console.print("[bold red]Forneça a descrição via --file, --text ou stdin.[/bold red]")
        raise typer.Exit(code=1)

    ctx = AppContext()
    resume_path = resume or ctx.resolve_resume_path()
    profile, _ = load_candidate_profile(
        resume_path=resume_path,
        cache_path=ctx.resume_cache_path,
        env=ctx.env,
        use_llm=not mock_llm,
    )
    index_store = IndexStore(ctx.index_path)
    backend = resolve_backend(ctx, mock_llm=mock_llm)

    resolved_mode: WorkMode | None = work_mode  # type: ignore[assignment]
    raw_job = build_manual_job(
        title=title,
        company=company,
        description=description,
        url=url,
        location=location,
        work_mode=resolved_mode,
    )
    outcome = process_single_job(
        ctx=ctx,
        raw_job=raw_job,
        profile=profile,
        index_store=index_store,
        backend=backend,
        force_pack=force_pack,
    )

    color = _score_color(outcome.evaluation.match_result.final_score)
    console.print(
        Panel.fit(
            f"[bold]{raw_job.title} @ {raw_job.company}[/bold]\n"
            f"Score Final: [{color}]{outcome.evaluation.match_result.final_score:.1f}/100[/{color}] | "
            f"Recomendação: [bold]{outcome.evaluation.career_analysis.recommendation}[/bold]\n"
            f"Resumo PT-BR: {outcome.evaluation.career_analysis.executive_summary}\n"
            f"Pasta de saída: [cyan]{outcome.output_dir}[/cyan]\n"
            f"PDF adaptado: [cyan]{outcome.pdf_path or 'Não gerado (abaixo do corte)'}[/cyan]",
            title="Vaga Avulsa Analisada",
        )
    )


@app.command("list")
def list_jobs(
    min_score: float = typer.Option(0.0, "--min-score", min=0.0, max=100.0),
    status: Optional[str] = typer.Option(
        None, "--status", help="Filtrar por status: nova, salva, aplicada, entrevista, descartada."
    ),
    source: Optional[str] = typer.Option(None, "--source", help="Filtrar por fonte."),
    limit: int = typer.Option(25, "--limit", min=1),
) -> None:
    """Lista vagas salvas no índice local ordenadas por score."""
    ctx = AppContext()
    store = IndexStore(ctx.index_path)
    entries = store.list_jobs(
        min_score=min_score,
        sources=[source] if source else None,
        statuses=[status] if status else None,  # type: ignore[list-item]
        limit=limit,
    )
    if not entries:
        console.print("[yellow]Nenhuma vaga encontrada com os filtros informados.[/yellow]")
        return

    table = Table(title=f"Vagas Indexadas ({len(entries)})")
    table.add_column("ID", style="dim")
    table.add_column("Score", justify="right")
    table.add_column("Status")
    table.add_column("Rec.")
    table.add_column("Cargo")
    table.add_column("Empresa")
    table.add_column("Modo")
    table.add_column("PDF")
    for entry in entries:
        color = _score_color(entry.final_score)
        table.add_row(
            entry.job_id[:8],
            f"[{color}]{entry.final_score:.1f}[/{color}]",
            entry.status,
            entry.recommendation,
            entry.title,
            entry.company,
            entry.work_mode,
            "Sim" if entry.pdf_path else "Não",
        )
    console.print(table)


@app.command("set-status")
def set_status(
    job_id: str = typer.Argument(..., help="job_id completo ou prefixo único (ex.: 8 primeiros chars)."),
    status: str = typer.Argument(..., help="Novo status: nova, salva, aplicada, entrevista, descartada."),
) -> None:
    """Atualiza o status de uma vaga em data/jobs_index.json."""
    valid_statuses: set[str] = {"nova", "salva", "aplicada", "entrevista", "descartada"}
    if status not in valid_statuses:
        console.print(f"[red]Status inválido.[/red] Use um de: {', '.join(sorted(valid_statuses))}")
        raise typer.Exit(code=1)

    ctx = AppContext()
    store = IndexStore(ctx.index_path)
    matches = [e for e in store.all_entries() if e.job_id.startswith(job_id)]
    if not matches:
        console.print(f"[red]Nenhuma vaga encontrada com ID iniciando por '{job_id}'.[/red]")
        raise typer.Exit(code=1)
    if len(matches) > 1:
        console.print(f"[yellow]Prefixo ambíguo ({len(matches)} vagas). Informe mais caracteres.[/yellow]")
        raise typer.Exit(code=1)

    target = matches[0]
    typed_status: JobStatus = status  # type: ignore[assignment]
    updated = store.update_status(target.job_id, typed_status)
    console.print(
        f"[green]Status atualizado:[/green] {updated.title} @ {updated.company} -> [bold]{updated.status}[/bold]"
    )


@app.command()
def ui(
    port: int = typer.Option(8501, "--port", help="Porta local do Dashboard Streamlit."),
) -> None:
    """Abre o Dashboard local em Streamlit."""
    dashboard_path = Path(__file__).resolve().parent / "dashboard" / "app.py"
    cmd = [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        str(dashboard_path),
        "--server.port",
        str(port),
    ]
    console.print(f"[cyan]Iniciando Dashboard Streamlit em http://localhost:{port} ...[/cyan]")
    raise typer.Exit(code=subprocess.call(cmd))


if __name__ == "__main__":
    app()
