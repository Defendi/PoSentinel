"""Testes de CLI e reporters para o comando `posentinel audit`."""

import json
from pathlib import Path

from typer.testing import CliRunner

from posentinel.cli.commands import app

runner = CliRunner()


def _setup_module(root: Path, *, full_sync: bool = False) -> Path:
    mod = root / "mod_cli"
    (mod / "i18n").mkdir(parents=True)
    (mod / "__manifest__.py").write_text("{'name': 'Mod CLI'}", encoding="utf-8")
    (mod / "model.py").write_text('_("Confirm")', encoding="utf-8")

    if full_sync:
        po_content = 'msgid ""\nmsgstr ""\n\nmsgid "Confirm"\nmsgstr "Confirmar"\n'
    else:
        po_content = (
            'msgid ""\nmsgstr ""\n\n'
            'msgid "Confirm"\nmsgstr ""\n\n'
            'msgid "Orphan"\nmsgstr "Órfão"\n'
        )
    (mod / "i18n" / "pt_BR.po").write_text(po_content, encoding="utf-8")
    return mod


def test_audit_cli_json_output_and_exit_codes(tmp_path: Path) -> None:
    mod_ok = _setup_module(tmp_path / "ok", full_sync=True)
    res_ok = runner.invoke(app, ["audit", str(mod_ok), "--format", "json"])
    assert res_ok.exit_code == 0
    payload_ok = json.loads(res_ok.stdout)
    assert payload_ok["modules"][0]["coverage_percent"] == 100.0
    assert payload_ok["modules"][0]["counts"]["translated"] == 1

    mod_div = _setup_module(tmp_path / "div", full_sync=False)
    res_div = runner.invoke(app, ["audit", str(mod_div), "--format", "json"])
    assert res_div.exit_code == 1
    payload_div = json.loads(res_div.stdout)
    assert payload_div["modules"][0]["counts"]["untranslated"] == 1
    assert payload_div["modules"][0]["counts"]["orphaned_in_po"] == 1


def test_audit_cli_fail_on_variants_and_console(tmp_path: Path) -> None:
    mod = _setup_module(tmp_path, full_sync=False)

    res_missing = runner.invoke(app, ["audit", str(mod), "--fail-on", "missing"])
    assert res_missing.exit_code == 0

    res_untrans = runner.invoke(app, ["audit", str(mod), "--fail-on", "untranslated"])
    assert res_untrans.exit_code == 1
    assert "SEM TRADUÇÃO" in res_untrans.stdout

    res_none = runner.invoke(app, ["audit", str(mod), "--fail-on", "none"])
    assert res_none.exit_code == 0


def test_audit_cli_operational_error_returns_exit_2(tmp_path: Path) -> None:
    res = runner.invoke(app, ["audit", str(tmp_path / "does_not_exist")])
    assert res.exit_code == 2


def test_cli_help_includes_audit_examples_and_exit_codes() -> None:
    root_help = runner.invoke(app, ["--help"])
    assert root_help.exit_code == 0
    assert "posentinel audit" in root_help.stdout
    assert "PO001 a PO010" in root_help.stdout

    audit_help = runner.invoke(app, ["audit", "--help"])
    assert audit_help.exit_code == 0
    assert "missing_in_po" in audit_help.stdout
    assert "orphaned_in_po" in audit_help.stdout
    assert "Códigos de saída" in audit_help.stdout
