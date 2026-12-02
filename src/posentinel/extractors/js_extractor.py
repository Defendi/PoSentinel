"""Extrator determinístico de termos traduzíveis em arquivos JavaScript/OWL Odoo."""

import re
from pathlib import Path

from posentinel.extractors.base import (
    is_translatable_text,
    normalize_term,
    relative_source_path,
)
from posentinel.models.audit import ExtractedTerm, TermSource

# Remove comentários JS mantendo quebras de linha para preservar números de linha
_JS_COMMENT_RE = re.compile(
    r"//[^\n]*|/\*[\s\S]*?\*/",
    re.MULTILINE,
)

# Captura _t("..."), _t('...'), _lt("..."), _lt('...') e template literals sem ${...}
_JS_TRANS_RE = re.compile(
    r"""\b(?P<fn>_lt|_t)\s*\(\s*(?:"""
    r""""(?P<dq>(?:\\.|[^"\\])*)"|"""
    r"""'(?P<sq>(?:\\.|[^'\\])*)'|"""
    r"""`(?P<bt>(?:\\.|[^`$\\])*)`"""
    r""")\s*(?:,|\))""",
    re.MULTILINE,
)


def _strip_comments_preserving_lines(text: str) -> str:
    def _replacer(match: re.Match[str]) -> str:
        return "\n" * match.group(0).count("\n")

    return _JS_COMMENT_RE.sub(_replacer, text)


def _unescape_js_string(raw: str) -> str:
    return (
        raw.replace(r"\"", '"')
        .replace(r"\'", "'")
        .replace(r"\`", "`")
        .replace(r"\n", "\n")
        .replace(r"\t", "\t")
        .replace(r"\\", "\\")
    )


class JsTermExtractor:
    """Extrai chamadas `_t(...)` e `_lt(...)` de arquivos JavaScript Odoo."""

    def extract(
        self,
        file_path: Path,
        module_name: str,
        module_root: Path | None = None,
    ) -> list[ExtractedTerm]:
        """Analisa um arquivo `.js` e retorna os termos encontrados com linha exata."""
        content = self._read_content(file_path)
        cleaned = _strip_comments_preserving_lines(content)
        rel_path = relative_source_path(file_path, module_root)

        terms: list[ExtractedTerm] = []
        for match in _JS_TRANS_RE.finditer(cleaned):
            raw_literal = match.group("dq") or match.group("sq") or match.group("bt")
            if raw_literal is None:
                continue
            text = normalize_term(_unescape_js_string(raw_literal))
            if not is_translatable_text(text):
                continue
            line = cleaned.count("\n", 0, match.start()) + 1
            terms.append(
                ExtractedTerm(
                    msgid=text,
                    module=module_name,
                    file_path=rel_path,
                    line=line,
                    source=TermSource.JAVASCRIPT,
                    context=match.group("fn"),
                )
            )
        return terms

    def _read_content(self, file_path: Path) -> str:
        try:
            return file_path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            return file_path.read_text(encoding="latin-1")
