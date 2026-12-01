"""Extrator determinístico de termos traduzíveis em arquivos Python via AST."""

import ast
from pathlib import Path

from posentinel.extractors.base import (
    is_translatable_text,
    normalize_term,
    relative_source_path,
)
from posentinel.models.audit import ExtractedTerm, TermSource

_TRANSLATION_CALLS: frozenset[str] = frozenset({"_", "_lt"})

_SCALAR_FIELD_TYPES: frozenset[str] = frozenset(
    {
        "Binary",
        "Boolean",
        "Char",
        "Date",
        "Datetime",
        "Float",
        "Html",
        "Integer",
        "Monetary",
        "Text",
    }
)

_ALL_FIELD_TYPES: frozenset[str] = _SCALAR_FIELD_TYPES | frozenset(
    {
        "Many2many",
        "Many2one",
        "One2many",
        "Reference",
        "Selection",
    }
)


class _OdooPythonVisitor(ast.NodeVisitor):
    """Percorre a AST Python coletando termos traduzíveis do ecossistema Odoo."""

    def __init__(self, module_name: str, rel_path: str) -> None:
        self._module_name = module_name
        self._rel_path = rel_path
        self.terms: list[ExtractedTerm] = []

    def visit_Call(self, node: ast.Call) -> None:
        if self._is_translation_call(node.func):
            self._extract_first_string_arg(node)
        elif field_type := self._get_odoo_field_type(node.func):
            self._extract_field_terms(node, field_type)

        self.generic_visit(node)

    def _is_translation_call(self, func: ast.expr) -> bool:
        if isinstance(func, ast.Name):
            return func.id in _TRANSLATION_CALLS
        if isinstance(func, ast.Attribute):
            # Cobre self.env._("...") e env._("...") introduzidos no Odoo 18+
            return func.attr in _TRANSLATION_CALLS
        return False

    def _get_odoo_field_type(self, func: ast.expr) -> str | None:
        if isinstance(func, ast.Attribute) and func.attr in _ALL_FIELD_TYPES:
            if isinstance(func.value, ast.Name) and func.value.id == "fields":
                return func.attr
            if isinstance(func.value, ast.Attribute) and func.value.attr == "fields":
                return func.attr
        return None

    def _extract_first_string_arg(self, node: ast.Call) -> None:
        if not node.args:
            return
        first = node.args[0]
        if isinstance(first, ast.Constant) and isinstance(first.value, str):
            self._add_term(first.value, first.lineno)

    def _extract_field_terms(self, node: ast.Call, field_type: str) -> None:
        # 1. Argumento posicional `string` em campos escalares (ex.: fields.Char("Nome"))
        if field_type in _SCALAR_FIELD_TYPES and node.args:
            first = node.args[0]
            if isinstance(first, ast.Constant) and isinstance(first.value, str):
                self._add_term(first.value, first.lineno, context="field_description")

        # 2. Argumento posicional `string` em Many2one("comodel", "Rótulo")
        if field_type == "Many2one" and len(node.args) >= 2:
            second = node.args[1]
            if isinstance(second, ast.Constant) and isinstance(second.value, str):
                self._add_term(second.value, second.lineno, context="field_description")

        # 3. Argumento posicional `selection` em fields.Selection([("k", "Label")])
        if field_type == "Selection" and node.args:
            self._extract_selection_items(node.args[0])

        # 4. Keyword arguments `string=`, `help=`, `selection=`
        for kw in node.keywords:
            if kw.arg in {"string", "help"}:
                if isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                    ctx = "field_description" if kw.arg == "string" else "help"
                    self._add_term(kw.value.value, kw.value.lineno, context=ctx)
            elif kw.arg == "selection" and field_type == "Selection":
                self._extract_selection_items(kw.value)

    def _extract_selection_items(self, expr: ast.expr) -> None:
        if not isinstance(expr, ast.List | ast.Tuple):
            return
        for item in expr.elts:
            if (
                isinstance(item, ast.Tuple | ast.List)
                and len(item.elts) >= 2
                and isinstance(item.elts[1], ast.Constant)
                and isinstance(item.elts[1].value, str)
            ):
                label = item.elts[1]
                self._add_term(str(label.value), label.lineno, context="selection")

    def _add_term(self, raw_text: str, line: int, context: str | None = None) -> None:
        normalized = normalize_term(raw_text)
        if not is_translatable_text(normalized):
            return
        self.terms.append(
            ExtractedTerm(
                msgid=normalized,
                module=self._module_name,
                file_path=self._rel_path,
                line=line,
                source=TermSource.PYTHON,
                context=context,
            )
        )


class PythonAstExtractor:
    """Extrai termos traduzíveis de arquivos `.py` Odoo usando `ast`."""

    def extract(
        self,
        file_path: Path,
        module_name: str,
        module_root: Path | None = None,
    ) -> list[ExtractedTerm]:
        """Analisa um arquivo Python via AST e devolve termos em ordem determinística."""
        source = self._read_source(file_path)
        tree = ast.parse(source, filename=str(file_path))
        rel_path = relative_source_path(file_path, module_root)
        visitor = _OdooPythonVisitor(module_name=module_name, rel_path=rel_path)
        visitor.visit(tree)
        return visitor.terms

    def _read_source(self, file_path: Path) -> str:
        try:
            return file_path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            return file_path.read_text(encoding="latin-1")
