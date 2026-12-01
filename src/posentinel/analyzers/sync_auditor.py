"""Auditor determinístico bidirecional entre código-fonte Odoo e arquivos .po."""

from collections import defaultdict
from pathlib import Path

from posentinel.extractors.base import normalize_term
from posentinel.extractors.module_scanner import DiscoveredModule, OdooModuleScanner
from posentinel.models.audit import (
    ModuleAuditSummary,
    SyncStatus,
    TermAuditItem,
    TermOccurrence,
)
from posentinel.models.entry import TranslationEntry
from posentinel.parser.po_parser import PoParser


class AuditOperationalError(Exception):
    """Erro operacional durante a auditoria de módulos Odoo (exit code 2)."""


class SyncAuditor:
    """Orquestra a extração de termos Odoo e a reconciliação bidirecional com o .po."""

    def __init__(
        self,
        scanner: OdooModuleScanner | None = None,
        parser: PoParser | None = None,
    ) -> None:
        self._scanner = scanner or OdooModuleScanner()
        self._parser = parser or PoParser()

    def audit_target(
        self,
        target: Path,
        target_lang: str = "pt_BR",
        explicit_po: Path | None = None,
        include_tests: bool = False,
        ignore_orphans: bool = False,
    ) -> list[ModuleAuditSummary]:
        """Audita um módulo Odoo único ou um diretório contendo múltiplos módulos."""
        try:
            modules = self._scanner.discover_modules(
                target=target,
                target_lang=target_lang,
                explicit_po=explicit_po,
            )
        except (FileNotFoundError, NotADirectoryError, ValueError) as err:
            raise AuditOperationalError(str(err)) from err

        return [
            self._audit_module(
                module=module,
                target_lang=target_lang,
                include_tests=include_tests,
                ignore_orphans=ignore_orphans,
            )
            for module in modules
        ]

    def _audit_module(
        self,
        module: DiscoveredModule,
        target_lang: str,
        include_tests: bool,
        ignore_orphans: bool,
    ) -> ModuleAuditSummary:
        extraction = self._scanner.extract_module(module, include_tests=include_tests)

        code_terms_by_msgid: dict[str, list[TermOccurrence]] = defaultdict(list)
        for term in extraction.terms:
            code_terms_by_msgid[term.msgid].append(
                TermOccurrence(
                    file_path=term.file_path,
                    line=term.line,
                    source=term.source,
                    context=term.context,
                )
            )

        po_entries_by_msgid = self._load_po_entries(module.po_path)
        items: list[TermAuditItem] = []

        # 1. Direção Código -> .po
        for msgid in sorted(code_terms_by_msgid):
            occurrences = tuple(code_terms_by_msgid[msgid])
            po_entries = po_entries_by_msgid.get(msgid)
            if not po_entries:
                items.append(
                    TermAuditItem(
                        msgid=msgid,
                        status=SyncStatus.MISSING_IN_PO,
                        module=module.name,
                        occurrences=occurrences,
                    )
                )
                continue

            status, chosen_entry = self._classify_po_entries(po_entries)
            items.append(
                TermAuditItem(
                    msgid=msgid,
                    status=status,
                    module=module.name,
                    occurrences=occurrences,
                    po_line=chosen_entry.line,
                    msgstr=chosen_entry.msgstr,
                )
            )

        # 2. Direção .po -> Código (órfãos)
        if not ignore_orphans:
            for msgid in sorted(po_entries_by_msgid):
                if msgid in code_terms_by_msgid:
                    continue
                entry = po_entries_by_msgid[msgid][0]
                items.append(
                    TermAuditItem(
                        msgid=msgid,
                        status=SyncStatus.ORPHANED_IN_PO,
                        module=module.name,
                        po_line=entry.line,
                        msgstr=entry.msgstr,
                    )
                )

        return ModuleAuditSummary(
            module_name=module.name,
            module_path=module.root_path.as_posix(),
            po_path=module.po_path.as_posix() if module.po_path else None,
            locale=target_lang,
            total_code_terms=len(code_terms_by_msgid),
            total_po_entries=len(po_entries_by_msgid),
            items=tuple(items),
            warnings=extraction.warnings,
        )

    def _load_po_entries(self, po_path: Path | None) -> dict[str, list[TranslationEntry]]:
        if po_path is None:
            return {}

        parse_result = self._parser.parse_file(po_path)
        fatal_errors = [iss for iss in parse_result.issues if iss.code == "SYS001"]
        if fatal_errors:
            raise AuditOperationalError(fatal_errors[0].message)

        by_msgid: dict[str, list[TranslationEntry]] = defaultdict(list)
        for entry in parse_result.entries:
            if entry.is_header:
                continue
            by_msgid[normalize_term(entry.msgid)].append(entry)
        return by_msgid

    def _classify_po_entries(
        self,
        entries: list[TranslationEntry],
    ) -> tuple[SyncStatus, TranslationEntry]:
        for entry in entries:
            if not entry.is_fuzzy and entry.all_translations:
                return SyncStatus.TRANSLATED, entry

        for entry in entries:
            if entry.is_fuzzy:
                return SyncStatus.FUZZY, entry

        return SyncStatus.UNTRANSLATED, entries[0]
