"""Testes da CLI (posentinel.cli.commands) via typer.testing.CliRunner."""

import json
import re
import runpy
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock

import anthropic
import pytest
from typer.testing import CliRunner

from posentinel import __version__
from posentinel.ai.models import TranslationSuggestion
from posentinel.cli.commands import app
from posentinel.models import Issue, TranslationEntry

runner = CliRunner()
FIXTURES_DIR = Path(__file__).parent / "fixtures"
_ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;]*m")


def _strip_ansi(text: str) -> str:
    return _ANSI_ESCAPE.sub("", text)


class TestScanExitCodes:
    def test_valid_file_returns_exit_0(self) -> None:
        result = runner.invoke(app, ["scan", str(FIXTURES_DIR / "valid.po")])

        assert result.exit_code == 0
        assert "PASSED" in result.stdout

    def test_invalid_file_returns_exit_1(self) -> None:
        result = runner.invoke(app, ["scan", str(FIXTURES_DIR / "invalid.po")])

        assert result.exit_code == 1
        assert "FAILED" in result.stdout

    def test_missing_file_returns_exit_2(self) -> None:
        result = runner.invoke(app, ["scan", "does_not_exist.po"])

        assert result.exit_code == 2

    def test_syntax_error_returns_exit_2_even_with_fail_on_none(self, tmp_path: Path) -> None:
        broken = tmp_path / "broken.po"
        broken.write_text("isso nao eh um arquivo po valido\n", encoding="utf-8")

        result = runner.invoke(app, ["scan", str(broken), "--fail-on", "none"])

        assert result.exit_code == 2

    def test_fail_on_none_always_returns_exit_0(self) -> None:
        result = runner.invoke(app, ["scan", str(FIXTURES_DIR / "invalid.po"), "--fail-on", "none"])

        assert result.exit_code == 0

    def test_fail_on_warning_blocks_on_warning_only_entry(self, tmp_path: Path) -> None:
        po_file = tmp_path / "fuzzy_only.po"
        po_file.write_text('#, fuzzy\nmsgid "Draft"\nmsgstr "Rascunho"\n', encoding="utf-8")

        default_result = runner.invoke(app, ["scan", str(po_file)])
        warning_result = runner.invoke(app, ["scan", str(po_file), "--fail-on", "warning"])

        assert default_result.exit_code == 0
        assert warning_result.exit_code == 1

    def test_empty_file_shows_warning_and_returns_exit_0(self, tmp_path: Path) -> None:
        empty_file = tmp_path / "empty.po"
        empty_file.write_text("", encoding="utf-8")

        result = runner.invoke(app, ["scan", str(empty_file)])

        assert result.exit_code == 0
        assert "vazio" in result.stdout.lower()

    def test_scans_directory_reporting_all_files(self, tmp_path: Path) -> None:
        d1 = tmp_path / "foo"
        d1.mkdir()
        (d1 / "pt_BR.po").write_text('msgid "x"\nmsgstr "y"\n', encoding="utf-8")
        d2 = tmp_path / "bar"
        d2.mkdir()
        (d2 / "pt_BR.po").write_text('msgid "x"\nmsgstr "y"\n', encoding="utf-8")

        result = runner.invoke(app, ["scan", str(tmp_path)])

        assert result.exit_code == 0
        assert "foo/pt_BR.po" in result.stdout.replace("\\", "/")
        assert "bar/pt_BR.po" in result.stdout.replace("\\", "/")


class TestScanJsonFormat:
    def test_produces_valid_json_payload(self) -> None:
        result = runner.invoke(app, ["scan", str(FIXTURES_DIR / "invalid.po"), "--format", "json"])

        payload = json.loads(result.stdout)
        assert len(payload["results"]) == 1
        assert payload["results"][0]["file_path"] == str(FIXTURES_DIR / "invalid.po")
        # Confirma que as issues contêm a chave msgstr
        for issue in payload["results"][0]["issues"]:
            assert "msgstr" in issue
        assert result.exit_code == 1


class TestScanBaselineAndIgnoreOptions:
    def test_scan_with_ignore_option_suppresses_selected_rules(self, tmp_path: Path) -> None:
        po_file = tmp_path / "fuzzy.po"
        po_file.write_text('#, fuzzy\nmsgid "Hello"\nmsgstr "Olá"\n', encoding="utf-8")

        # Sem ignore, falha ou gera warning
        res1 = runner.invoke(app, ["scan", str(po_file), "--fail-on", "warning"])
        assert res1.exit_code == 1

        # Com ignore PO006, passa com exit 0
        res2 = runner.invoke(
            app, ["scan", str(po_file), "--fail-on", "warning", "--ignore", "PO006"]
        )
        assert res2.exit_code == 0

    def test_scan_with_baseline_option(self, tmp_path: Path) -> None:
        base_file = tmp_path / "base.po"
        base_file.write_text('msgid "A"\nmsgstr ""\n', encoding="utf-8")

        target_file = tmp_path / "target.po"
        target_file.write_text('msgid "A"\nmsgstr ""\n\nmsgid "B"\nmsgstr "OK"\n', encoding="utf-8")

        # Com baseline apontando para base_file, o erro pré-existente de "A" é filtrado
        result = runner.invoke(app, ["scan", str(target_file), "--baseline", str(base_file)])
        assert result.exit_code == 0


class TestHelpExamples:
    def test_root_help_includes_usage_examples(self) -> None:
        result = runner.invoke(app, ["--help"])

        assert result.exit_code == 0
        assert "Exemplos:" in result.stdout
        assert "posentinel scan pt_BR.po" in result.stdout

    def test_scan_help_includes_usage_examples(self) -> None:
        result = runner.invoke(app, ["scan", "--help"])

        assert result.exit_code == 0
        output = _strip_ansi(result.stdout)
        assert "Exemplos:" in output
        assert "--fail-on warning" in output


class TestRulesCommand:
    def test_lists_all_six_rule_codes(self) -> None:
        result = runner.invoke(app, ["rules"])

        assert result.exit_code == 0
        for code in ["PO001", "PO002", "PO003", "PO004", "PO005", "PO006"]:
            assert code in result.stdout


class TestVersionCommand:
    def test_prints_installed_version(self) -> None:
        result = runner.invoke(app, ["version"])

        assert result.exit_code == 0
        assert __version__ in result.stdout


class TestInitClaudeAgent:
    def test_init_claude_agent_creates_subagent_file(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["init-claude-agent", "--path", str(tmp_path)])

        assert result.exit_code == 0
        agent_path = tmp_path / ".claude" / "agents" / "posentinel-translator.md"
        assert agent_path.exists()
        content = agent_path.read_text(encoding="utf-8")
        assert "name: posentinel-translator" in content
        assert "posentinel scan" in content

    def test_init_claude_agent_aborts_without_force_if_exists(self, tmp_path: Path) -> None:
        agent_path = tmp_path / ".claude" / "agents" / "posentinel-translator.md"
        agent_path.parent.mkdir(parents=True, exist_ok=True)
        agent_path.write_text("existing content", encoding="utf-8")

        result = runner.invoke(app, ["init-claude-agent", "--path", str(tmp_path)])

        assert result.exit_code == 1
        assert "já existe" in result.stderr or "já existe" in result.stdout
        assert agent_path.read_text(encoding="utf-8") == "existing content"

    def test_init_claude_agent_overwrites_with_force(self, tmp_path: Path) -> None:
        agent_path = tmp_path / ".claude" / "agents" / "posentinel-translator.md"
        agent_path.parent.mkdir(parents=True, exist_ok=True)
        agent_path.write_text("existing content", encoding="utf-8")

        result = runner.invoke(app, ["init-claude-agent", "--path", str(tmp_path), "--force"])

        assert result.exit_code == 0
        content = agent_path.read_text(encoding="utf-8")
        assert "name: posentinel-translator" in content

    def test_init_claude_flag(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.chdir(tmp_path)
        result = runner.invoke(app, ["--init-claude"])

        assert result.exit_code == 0
        agent_path = tmp_path / ".claude" / "agents" / "posentinel-translator.md"
        assert agent_path.exists()
        assert "name: posentinel-translator" in agent_path.read_text(encoding="utf-8")


class TestMainEntryPoint:
    def test_python_dash_m_posentinel_runs_the_cli(self) -> None:
        result = subprocess.run(
            [sys.executable, "-m", "posentinel", "version"],
            capture_output=True,
            text=True,
            check=False,
        )

        assert result.returncode == 0
        assert __version__ in result.stdout

    def test_running_main_module_directly_invokes_the_app(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(sys, "argv", ["posentinel", "version"])

        with pytest.raises(SystemExit) as exc_info:
            runpy.run_module("posentinel", run_name="__main__")

        assert exc_info.value.code == 0


def _make_auth_error() -> anthropic.AuthenticationError:
    response = MagicMock(status_code=401, headers={})
    return anthropic.AuthenticationError("Invalid API key", response=response, body=None)


class _StubSuggester:
    def __init__(self, msgstr: str = "Olá", *, raise_auth_error: bool = False) -> None:
        self._msgstr = msgstr
        self._raise_auth_error = raise_auth_error

    def suggest(
        self,
        _entry: TranslationEntry,
        _issue: Issue,
        _source_language: str,
        _target_language: str,
    ) -> TranslationSuggestion:
        if self._raise_auth_error:
            raise _make_auth_error()
        return TranslationSuggestion(msgstr=self._msgstr)


class TestScanAiTranslation:
    def test_no_translation_does_not_instantiate_suggester(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (tmp_path / "posentinel.toml").write_text("[ai]\nenabled = true\n", encoding="utf-8")
        po_file = tmp_path / "pt_BR.po"
        po_file.write_text('msgid "Hello"\nmsgstr ""\n', encoding="utf-8")

        called = False

        def _fail_factory(**_kwargs: object) -> object:
            nonlocal called
            called = True
            raise AssertionError("TranslationSuggester não deveria ser instanciado")

        monkeypatch.setattr("posentinel.cli.commands.TranslationSuggester", _fail_factory)

        result = runner.invoke(app, ["scan", str(po_file), "--no-translation"])

        assert result.exit_code == 0
        assert called is False

    def test_translation_auto_translate_console_and_json(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        captured: dict[str, object] = {}

        def _fake_factory(
            model: str, provider: str = "anthropic", base_url: str | None = None
        ) -> _StubSuggester:
            captured["model"] = model
            captured["provider"] = provider
            captured["base_url"] = base_url
            return _StubSuggester(msgstr="Olá")

        monkeypatch.setattr("posentinel.cli.commands.TranslationSuggester", _fake_factory)

        po_console = tmp_path / "console.po"
        po_console.write_text('msgid "Hello"\nmsgstr ""\n', encoding="utf-8")

        res_console = runner.invoke(
            app,
            [
                "scan",
                str(po_console),
                "--translation",
                "--auto-translate",
                "--ai-model",
                "claude-3-5-haiku-latest",
            ],
        )

        assert res_console.exit_code == 0
        assert captured["model"] == "claude-3-5-haiku-latest"
        assert 'msgstr "Olá"' in po_console.read_text(encoding="utf-8")
        assert "Traduções (IA)" in res_console.stdout
        assert "Olá" in res_console.stdout

        po_json = tmp_path / "json_out.po"
        po_json.write_text('msgid "World"\nmsgstr ""\n', encoding="utf-8")

        res_json = runner.invoke(
            app,
            [
                "scan",
                str(po_json),
                "--translation",
                "--auto-translate",
                "--ai-model",
                "claude-3-5-haiku-latest",
                "--format",
                "json",
            ],
        )

        assert res_json.exit_code == 0
        payload = json.loads(res_json.stdout)
        file_result = payload["results"][0]
        assert "ai_changes" in file_result
        changes = file_result["ai_changes"]
        assert len(changes) == 1
        assert changes[0]["msgid"] == "World"
        assert changes[0]["new_msgstr"] == "Olá"
        assert changes[0]["applied"] is True

    def test_interactive_translation_accept_and_reject(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            "posentinel.cli.commands.TranslationSuggester",
            lambda **_kwargs: _StubSuggester(msgstr="Olá"),
        )

        po_accept = tmp_path / "accept.po"
        po_accept.write_text('msgid "Hello"\nmsgstr ""\n', encoding="utf-8")

        res_accept = runner.invoke(
            app,
            ["scan", str(po_accept), "--translation", "--no-auto-translate"],
            input="y\n",
        )

        assert res_accept.exit_code == 0
        assert "Aplicar esta tradução?" in res_accept.stdout
        assert "Traduções (IA)" in res_accept.stdout
        assert 'msgstr "Olá"' in po_accept.read_text(encoding="utf-8")

        po_reject = tmp_path / "reject.po"
        po_reject.write_text('msgid "Hello"\nmsgstr ""\n', encoding="utf-8")

        res_reject = runner.invoke(
            app,
            ["scan", str(po_reject), "--translation", "--no-auto-translate"],
            input="n\n",
        )

        assert res_reject.exit_code == 0
        assert "Aplicar esta tradução?" in res_reject.stdout
        assert 'msgstr ""' in po_reject.read_text(encoding="utf-8")

    def test_auth_error_on_init_mandatory_returns_exit_2(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        po_file = tmp_path / "pt_BR.po"
        po_file.write_text('msgid "Hello"\nmsgstr ""\n', encoding="utf-8")

        def _raise_auth(**_kwargs: object) -> object:
            raise _make_auth_error()

        monkeypatch.setattr("posentinel.cli.commands.TranslationSuggester", _raise_auth)
        monkeypatch.setattr(sys.stdout, "isatty", lambda: False)

        result = runner.invoke(app, ["scan", str(po_file), "--translation"])

        assert result.exit_code == 2
        assert "Falha de autenticação na IA" in result.stderr
        assert "API Key" in result.stderr

    def test_auth_error_on_init_optional_falls_back_to_linter(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (tmp_path / "posentinel.toml").write_text("[ai]\nenabled = true\n", encoding="utf-8")
        po_file = tmp_path / "pt_BR.po"
        po_file.write_text('msgid "Hello %s"\nmsgstr "Olá"\n', encoding="utf-8")

        def _raise_auth(**_kwargs: object) -> object:
            raise _make_auth_error()

        monkeypatch.setattr("posentinel.cli.commands.TranslationSuggester", _raise_auth)
        monkeypatch.setattr(sys.stdout, "isatty", lambda: False)

        result = runner.invoke(app, ["scan", str(po_file)])

        assert result.exit_code == 1
        assert "FAILED" in result.stdout
        assert "Falha de autenticação na IA" in result.stderr

    def test_auth_error_on_suggest_mandatory_returns_exit_2(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        po_file = tmp_path / "pt_BR.po"
        po_file.write_text('msgid "Hello"\nmsgstr ""\n', encoding="utf-8")

        monkeypatch.setattr(
            "posentinel.cli.commands.TranslationSuggester",
            lambda **_kwargs: _StubSuggester(raise_auth_error=True),
        )

        result = runner.invoke(app, ["scan", str(po_file), "--translation"])

        assert result.exit_code == 2
        assert "Falha de autenticação na IA" in result.stderr
        assert "API Key" in result.stderr

    def test_auth_error_on_suggest_optional_falls_back_to_linter(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (tmp_path / "posentinel.toml").write_text("[ai]\nenabled = true\n", encoding="utf-8")
        po_file = tmp_path / "pt_BR.po"
        po_file.write_text('msgid "Hello %s"\nmsgstr "Olá"\n', encoding="utf-8")

        monkeypatch.setattr(
            "posentinel.cli.commands.TranslationSuggester",
            lambda **_kwargs: _StubSuggester(raise_auth_error=True),
        )

        result = runner.invoke(app, ["scan", str(po_file)])

        assert result.exit_code == 1
        assert "FAILED" in result.stdout
        assert "Falha de autenticação na IA" in result.stderr
