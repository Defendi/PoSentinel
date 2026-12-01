"""Testes unitários e de integração do SyncAuditor (reconciliação bidirecional)."""

from pathlib import Path

import pytest

from posentinel.analyzers.sync_auditor import AuditOperationalError, SyncAuditor
from posentinel.models import SyncStatus


def _create_odoo_module(root: Path, name: str = "demo_mod") -> Path:
    mod = root / name
    (mod / "models").mkdir(parents=True)
    (mod / "views").mkdir()
    (mod / "i18n").mkdir()
    (mod / "__manifest__.py").write_text("{'name': 'Demo'}", encoding="utf-8")
    (mod / "models" / "demo.py").write_text(
        """from odoo import _, fields, models

class Demo(models.Model):
    _name = "demo.model"
    name = fields.Char(string="Name")

    def run(self):
        return _("Missing Term")
""",
        encoding="utf-8",
    )
    (mod / "views" / "demo.xml").write_text(
        '<odoo><menuitem id="m1" name="Fuzzy Term"/><menuitem id="m2" name="Empty Term"/></odoo>',
        encoding="utf-8",
    )
    (mod / "i18n" / "pt_BR.po").write_text(
        """msgid ""
msgstr ""
"Language: pt_BR\\n"
"Content-Type: text/plain; charset=UTF-8\\n"

msgid "Name"
msgstr "Nome"

msgid "Empty Term"
msgstr ""

#, fuzzy
msgid "Fuzzy Term"
msgstr "Termo Difuso"

msgid "Old Removed Term"
msgstr "Termo Removido"
""",
        encoding="utf-8",
    )
    return mod


def test_sync_auditor_bidirectional_classification(tmp_path: Path) -> None:
    mod = _create_odoo_module(tmp_path)
    summaries = SyncAuditor().audit_target(mod, target_lang="pt_BR")

    assert len(summaries) == 1
    s = summaries[0]
    assert s.module_name == "demo_mod"
    assert s.total_code_terms == 4
    assert s.total_po_entries == 4
    assert s.translated_count == 1
    assert s.missing_count == 1
    assert s.untranslated_count == 1
    assert s.fuzzy_count == 1
    assert s.orphaned_count == 1
    assert s.coverage_percent == 25.0

    by_msgid = {item.msgid: item for item in s.items}
    assert by_msgid["Name"].status == SyncStatus.TRANSLATED
    assert by_msgid["Missing Term"].status == SyncStatus.MISSING_IN_PO
    assert by_msgid["Empty Term"].status == SyncStatus.UNTRANSLATED
    assert by_msgid["Fuzzy Term"].status == SyncStatus.FUZZY
    assert by_msgid["Old Removed Term"].status == SyncStatus.ORPHANED_IN_PO


def test_sync_auditor_ignore_orphans_and_missing_po(tmp_path: Path) -> None:
    mod = _create_odoo_module(tmp_path)
    summaries = SyncAuditor().audit_target(mod, target_lang="pt_BR", ignore_orphans=True)
    assert summaries[0].orphaned_count == 0

    (mod / "i18n" / "pt_BR.po").unlink()
    no_po = SyncAuditor().audit_target(mod, target_lang="pt_BR")
    assert no_po[0].po_path is None
    assert no_po[0].missing_count == 4
    assert no_po[0].coverage_percent == 0.0


def test_sync_auditor_explicit_po_missing_raises_operational_error(tmp_path: Path) -> None:
    mod = _create_odoo_module(tmp_path)
    with pytest.raises(AuditOperationalError):
        SyncAuditor().audit_target(mod, explicit_po=tmp_path / "missing.po")
