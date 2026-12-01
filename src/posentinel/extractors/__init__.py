"""Extratores determinísticos de termos traduzíveis para módulos Odoo."""

from posentinel.extractors.base import TermExtractor
from posentinel.extractors.js_extractor import JsTermExtractor
from posentinel.extractors.module_scanner import DiscoveredModule, OdooModuleScanner
from posentinel.extractors.python_ast import PythonAstExtractor
from posentinel.extractors.xml_extractor import XmlTermExtractor

__all__ = [
    "DiscoveredModule",
    "JsTermExtractor",
    "OdooModuleScanner",
    "PythonAstExtractor",
    "TermExtractor",
    "XmlTermExtractor",
]
