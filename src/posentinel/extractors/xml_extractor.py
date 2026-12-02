"""Extrator determinístico de termos traduzíveis em arquivos XML/QWeb/OWL do Odoo."""

import xml.etree.ElementTree as ET
from pathlib import Path
from xml.parsers import expat

from posentinel.extractors.base import (
    is_translatable_text,
    normalize_term,
    relative_source_path,
)
from posentinel.models.audit import ExtractedTerm, TermSource

_TRANSLATABLE_ATTRS: tuple[str, ...] = (
    "string",
    "help",
    "placeholder",
    "title",
    "confirm",
    "alt",
    "aria-label",
    "sum",
    "avg",
)

_IGNORED_TEXT_TAGS: frozenset[str] = frozenset({"script", "style"})
_ACTION_FIELD_NAMES: frozenset[str] = frozenset({"name", "help"})


def _parse_xml_with_lines(content: str) -> tuple[ET.Element, dict[int, int]]:
    """Faz parsing XML via expat preservando o número de linha 1-based de cada elemento."""
    parser = expat.ParserCreate()
    builder = ET.TreeBuilder()
    line_map: dict[int, int] = {}

    def start_handler(name: str, attrs: dict[str, str]) -> None:
        elem = builder.start(name, attrs)
        line_map[id(elem)] = parser.CurrentLineNumber

    parser.StartElementHandler = start_handler
    parser.EndElementHandler = builder.end
    parser.CharacterDataHandler = builder.data
    parser.Parse(content.encode("utf-8"), True)
    root = builder.close()
    return root, line_map


class XmlTermExtractor:
    """Extrai termos traduzíveis de views, menus, actions e templates QWeb/OWL."""

    def extract(
        self,
        file_path: Path,
        module_name: str,
        module_root: Path | None = None,
    ) -> list[ExtractedTerm]:
        """Analisa um arquivo XML e retorna termos traduzíveis ordenados por aparição."""
        content = self._read_content(file_path)
        root, line_map = _parse_xml_with_lines(content)
        rel_path = relative_source_path(file_path, module_root)
        source = TermSource.QWEB_OWL if "/static/" in f"/{rel_path}" else TermSource.XML

        terms: list[ExtractedTerm] = []
        self._walk(
            elem=root,
            line_map=line_map,
            module_name=module_name,
            rel_path=rel_path,
            source=source,
            in_template=root.tag == "template" or source == TermSource.QWEB_OWL,
            record_model=None,
            terms=terms,
        )
        return terms

    def _read_content(self, file_path: Path) -> str:
        try:
            return file_path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            return file_path.read_text(encoding="latin-1")

    def _walk(
        self,
        elem: ET.Element,
        line_map: dict[int, int],
        module_name: str,
        rel_path: str,
        source: TermSource,
        in_template: bool,
        record_model: str | None,
        terms: list[ExtractedTerm],
    ) -> None:
        if elem.attrib.get("t-translation") == "off":
            return

        tag = elem.tag.split("}")[-1]
        if tag in _IGNORED_TEXT_TAGS:
            return

        line = line_map.get(id(elem), 1)
        current_model = elem.attrib.get("model", record_model) if tag == "record" else record_model
        is_template_scope = (
            in_template
            or tag == "template"
            or (tag == "field" and elem.attrib.get("name") == "arch")
        )

        # 1. Atributos traduzíveis padrão Odoo
        for attr in _TRANSLATABLE_ATTRS:
            val = elem.attrib.get(attr)
            if val is not None:
                self._append_term(terms, val, module_name, rel_path, line, source, context=attr)

        # 2. <menuitem name="..."/>
        if tag == "menuitem":
            menu_name = elem.attrib.get("name")
            if menu_name is not None:
                self._append_term(
                    terms, menu_name, module_name, rel_path, line, source, context="menuitem"
                )

        # 3. <field name="name|help"> dentro de <record model="ir.actions.*">
        if (
            tag == "field"
            and current_model is not None
            and current_model.startswith("ir.actions.")
            and elem.attrib.get("name") in _ACTION_FIELD_NAMES
            and elem.text is not None
        ):
            self._append_term(
                terms,
                elem.text,
                module_name,
                rel_path,
                line,
                source,
                context=f"action_{elem.attrib.get('name')}",
            )

        # 4. Textos visíveis em QWeb / OWL
        if is_template_scope and tag != "field" and elem.text is not None:
            self._append_term(terms, elem.text, module_name, rel_path, line, source, context="qweb")

        for child in elem:
            self._walk(
                elem=child,
                line_map=line_map,
                module_name=module_name,
                rel_path=rel_path,
                source=source,
                in_template=is_template_scope,
                record_model=current_model,
                terms=terms,
            )
            if is_template_scope and child.tail is not None:
                child_line = line_map.get(id(child), line)
                self._append_term(
                    terms, child.tail, module_name, rel_path, child_line, source, context="qweb"
                )

    def _append_term(
        self,
        terms: list[ExtractedTerm],
        raw_text: str,
        module_name: str,
        rel_path: str,
        line: int,
        source: TermSource,
        context: str | None = None,
    ) -> None:
        normalized = (
            normalize_term(raw_text.strip()) if context == "qweb" else normalize_term(raw_text)
        )
        if not is_translatable_text(normalized):
            return
        terms.append(
            ExtractedTerm(
                msgid=normalized,
                module=module_name,
                file_path=rel_path,
                line=line,
                source=source,
                context=context,
            )
        )
