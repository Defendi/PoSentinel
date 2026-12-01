"""Modelos de domínio imutáveis para auditoria bidirecional Código Odoo <-> .po."""

from dataclasses import dataclass
from enum import StrEnum


class TermSource(StrEnum):
    """Origem do termo traduzível extraído do código-fonte Odoo."""

    PYTHON = "python"
    XML = "xml"
    JAVASCRIPT = "javascript"
    QWEB_OWL = "qweb_owl"


class SyncStatus(StrEnum):
    """Estado de sincronização de um termo entre código Odoo e arquivo .po."""

    TRANSLATED = "translated"
    UNTRANSLATED = "untranslated"
    FUZZY = "fuzzy"
    MISSING_IN_PO = "missing_in_po"
    ORPHANED_IN_PO = "orphaned_in_po"


@dataclass(frozen=True, slots=True)
class TermOccurrence:
    """Ocorrência individual de um termo em um arquivo-fonte do módulo Odoo."""

    file_path: str
    line: int
    source: TermSource
    context: str | None = None


@dataclass(frozen=True, slots=True)
class ExtractedTerm:
    """Termo traduzível extraído deterministicamente de um arquivo-fonte Odoo."""

    msgid: str
    module: str
    file_path: str
    line: int
    source: TermSource
    context: str | None = None


@dataclass(frozen=True, slots=True)
class TermAuditItem:
    """Resultado consolidado da reconciliação de um termo único no módulo."""

    msgid: str
    status: SyncStatus
    module: str
    occurrences: tuple[TermOccurrence, ...] = ()
    po_line: int | None = None
    msgstr: str | None = None


@dataclass(frozen=True, slots=True)
class ModuleAuditSummary:
    """Resumo completo da auditoria bidirecional de um módulo Odoo."""

    module_name: str
    module_path: str
    po_path: str | None
    locale: str
    total_code_terms: int
    total_po_entries: int
    items: tuple[TermAuditItem, ...] = ()
    warnings: tuple[str, ...] = ()

    @property
    def translated_count(self) -> int:
        return sum(1 for item in self.items if item.status == SyncStatus.TRANSLATED)

    @property
    def untranslated_count(self) -> int:
        return sum(1 for item in self.items if item.status == SyncStatus.UNTRANSLATED)

    @property
    def fuzzy_count(self) -> int:
        return sum(1 for item in self.items if item.status == SyncStatus.FUZZY)

    @property
    def missing_count(self) -> int:
        return sum(1 for item in self.items if item.status == SyncStatus.MISSING_IN_PO)

    @property
    def orphaned_count(self) -> int:
        return sum(1 for item in self.items if item.status == SyncStatus.ORPHANED_IN_PO)

    @property
    def coverage_percent(self) -> float:
        """Percentual de termos do código com tradução válida e não-fuzzy no .po."""
        if self.total_code_terms == 0:
            return 100.0
        return round((self.translated_count / self.total_code_terms) * 100.0, 2)
