"""Apresentação formatada da auditoria bidirecional Odoo <-> .po via Rich."""

from rich.console import Console
from rich.table import Table

from posentinel.models.audit import ModuleAuditSummary, SyncStatus

_STATUS_LABELS: dict[SyncStatus, tuple[str, str]] = {
    SyncStatus.MISSING_IN_PO: ("AUSENTE NO .PO", "bold red"),
    SyncStatus.UNTRANSLATED: ("SEM TRADUÇÃO", "red"),
    SyncStatus.FUZZY: ("FUZZY", "yellow"),
    SyncStatus.ORPHANED_IN_PO: ("ÓRFÃO NO .PO", "magenta"),
    SyncStatus.TRANSLATED: ("TRADUZIDO", "green"),
}


class AuditConsoleReporter:
    """Exibe no terminal o resumo de cobertura e as divergências de sincronização."""

    def __init__(self, console: Console | None = None) -> None:
        self._console = console or Console()

    def report(self, summaries: list[ModuleAuditSummary]) -> None:
        """Imprime o relatório de auditoria de cada módulo Odoo analisado."""
        for summary in summaries:
            self._report_module(summary)

    def _report_module(self, summary: ModuleAuditSummary) -> None:
        po_label = summary.po_path or f"(ausente: i18n/{summary.locale}.po)"
        self._console.print(
            f"[bold]{summary.module_name}[/bold] — {po_label} "
            f"(código: {summary.total_code_terms}, .po: {summary.total_po_entries}, "
            f"cobertura: [bold]{summary.coverage_percent:.1f}%[/bold])"
        )

        for warning in summary.warnings:
            self._console.print(f"[yellow]AVISO:[/yellow] {warning}")

        divergences = [item for item in summary.items if item.status != SyncStatus.TRANSLATED]
        if divergences:
            table = Table(show_header=True, header_style="bold")
            table.add_column("Status")
            table.add_column("Termo (msgid)")
            table.add_column("Origem (Código)")
            table.add_column("Linha .po")

            for item in divergences:
                label, style = _STATUS_LABELS[item.status]
                origin = (
                    f"{item.occurrences[0].file_path}:{item.occurrences[0].line}"
                    if item.occurrences
                    else "—"
                )
                if len(item.occurrences) > 1:
                    origin += f" (+{len(item.occurrences) - 1})"
                po_line = str(item.po_line) if item.po_line is not None else "—"
                table.add_row(
                    f"[{style}]{label}[/{style}]",
                    item.msgid,
                    origin,
                    po_line,
                )

            self._console.print(table)

        self._console.print(
            f"Resumo: {summary.translated_count} traduzido(s), "
            f"{summary.missing_count} ausente(s) no .po, "
            f"{summary.untranslated_count} sem tradução, "
            f"{summary.fuzzy_count} fuzzy, "
            f"{summary.orphaned_count} órfão(s) no .po."
        )
        self._console.print()
