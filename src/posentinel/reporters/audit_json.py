"""Serialização JSON estruturada da auditoria bidirecional Código Odoo <-> .po."""

import json

from posentinel.models.audit import ModuleAuditSummary, TermAuditItem


class AuditJsonReporter:
    """Serializa os resultados da auditoria bidirecional para consumo em CI/CD e automações."""

    def report(self, summaries: list[ModuleAuditSummary]) -> str:
        """Gera payload JSON estável e indentado para a lista de módulos auditados."""
        payload = {
            "modules": [self._module_to_dict(summary) for summary in summaries],
        }
        return json.dumps(payload, ensure_ascii=False, indent=2)

    def _module_to_dict(self, summary: ModuleAuditSummary) -> dict[str, object]:
        return {
            "module": summary.module_name,
            "module_path": summary.module_path,
            "po_path": summary.po_path,
            "locale": summary.locale,
            "total_code_terms": summary.total_code_terms,
            "total_po_entries": summary.total_po_entries,
            "coverage_percent": summary.coverage_percent,
            "counts": {
                "translated": summary.translated_count,
                "untranslated": summary.untranslated_count,
                "fuzzy": summary.fuzzy_count,
                "missing_in_po": summary.missing_count,
                "orphaned_in_po": summary.orphaned_count,
            },
            "warnings": list(summary.warnings),
            "items": [self._item_to_dict(item) for item in summary.items],
        }

    def _item_to_dict(self, item: TermAuditItem) -> dict[str, object]:
        return {
            "msgid": item.msgid,
            "status": item.status.value,
            "module": item.module,
            "po_line": item.po_line,
            "msgstr": item.msgstr,
            "occurrences": [
                {
                    "file_path": occ.file_path,
                    "line": occ.line,
                    "source": occ.source.value,
                    "context": occ.context,
                }
                for occ in item.occurrences
            ],
        }
