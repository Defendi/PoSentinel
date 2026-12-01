"""Scanner determinístico de módulos Odoo e seus arquivos-fonte."""

from dataclasses import dataclass
from pathlib import Path
from xml.parsers.expat import ExpatError

from posentinel.extractors.js_extractor import JsTermExtractor
from posentinel.extractors.python_ast import PythonAstExtractor
from posentinel.extractors.xml_extractor import XmlTermExtractor
from posentinel.models.audit import ExtractedTerm

_MANIFEST_NAMES: tuple[str, ...] = ("__manifest__.py", "__openerp__.py")
_DEFAULT_IGNORED_DIRS: frozenset[str] = frozenset(
    {
        "__pycache__",
        ".git",
        ".hg",
        ".svn",
        ".venv",
        "venv",
        "node_modules",
        "migrations",
    }
)


@dataclass(frozen=True, slots=True)
class DiscoveredModule:
    """Representa um módulo Odoo descoberto no sistema de arquivos."""

    name: str
    root_path: Path
    po_path: Path | None


@dataclass(frozen=True, slots=True)
class ModuleExtractionResult:
    """Termos extraídos e eventuais avisos de parsing de um módulo Odoo."""

    module: DiscoveredModule
    terms: tuple[ExtractedTerm, ...]
    warnings: tuple[str, ...] = ()


class OdooModuleScanner:
    """Descobre módulos Odoo e extrai deterministicamente seus termos traduzíveis."""

    def __init__(
        self,
        python_extractor: PythonAstExtractor | None = None,
        xml_extractor: XmlTermExtractor | None = None,
        js_extractor: JsTermExtractor | None = None,
    ) -> None:
        self._python = python_extractor or PythonAstExtractor()
        self._xml = xml_extractor or XmlTermExtractor()
        self._js = js_extractor or JsTermExtractor()

    def discover_modules(
        self,
        target: Path,
        target_lang: str = "pt_BR",
        explicit_po: Path | None = None,
    ) -> list[DiscoveredModule]:
        """Descobre um módulo único ou múltiplos módulos sob um diretório raiz."""
        if not target.exists():
            raise FileNotFoundError(f"Caminho não encontrado: {target}")

        if target.is_file():
            raise NotADirectoryError(
                f"O alvo '{target}' deve ser um diretório de módulo ou de addons."
            )

        if self._is_module_dir(target):
            po_path = self._resolve_po_path(target, target_lang, explicit_po)
            return [DiscoveredModule(name=target.name, root_path=target, po_path=po_path)]

        if explicit_po is not None:
            raise ValueError(
                "A opção '--po' só pode ser usada ao auditar um único módulo Odoo."
            )

        modules: list[DiscoveredModule] = []
        for child in sorted(target.iterdir()):
            if child.is_dir() and not child.name.startswith(".") and self._is_module_dir(child):
                po_path = self._resolve_po_path(child, target_lang, explicit_po=None)
                modules.append(DiscoveredModule(name=child.name, root_path=child, po_path=po_path))

        if not modules:
            raise ValueError(
                f"Nenhum módulo Odoo (com __manifest__.py) encontrado em '{target}'."
            )
        return modules

    def extract_module(
        self,
        module: DiscoveredModule,
        include_tests: bool = False,
    ) -> ModuleExtractionResult:
        """Extrai todos os termos traduzíveis de `.py`, `.xml` e `.js` do módulo."""
        terms: list[ExtractedTerm] = []
        warnings: list[str] = []

        for file_path in self._iter_source_files(module.root_path, include_tests=include_tests):
            suffix = file_path.suffix.lower()
            try:
                if suffix == ".py":
                    terms.extend(self._python.extract(file_path, module.name, module.root_path))
                elif suffix == ".xml":
                    terms.extend(self._xml.extract(file_path, module.name, module.root_path))
                elif suffix == ".js" and not file_path.name.endswith(".min.js"):
                    terms.extend(self._js.extract(file_path, module.name, module.root_path))
            except (SyntaxError, ExpatError, OSError) as err:
                rel = file_path.relative_to(module.root_path).as_posix()
                warnings.append(f"Falha ao analisar '{rel}': {err}")

        ordered = tuple(
            sorted(terms, key=lambda t: (t.file_path, t.line, t.msgid, t.source.value))
        )
        return ModuleExtractionResult(
            module=module,
            terms=ordered,
            warnings=tuple(warnings),
        )

    def _is_module_dir(self, directory: Path) -> bool:
        return any((directory / name).is_file() for name in _MANIFEST_NAMES)

    def _resolve_po_path(
        self,
        module_dir: Path,
        target_lang: str,
        explicit_po: Path | None,
    ) -> Path | None:
        if explicit_po is not None:
            if not explicit_po.is_file():
                raise FileNotFoundError(f"Arquivo .po informado não encontrado: {explicit_po}")
            return explicit_po

        candidate = module_dir / "i18n" / f"{target_lang}.po"
        return candidate if candidate.is_file() else None

    def _iter_source_files(self, root: Path, include_tests: bool) -> list[Path]:
        ignored = set(_DEFAULT_IGNORED_DIRS)
        if not include_tests:
            ignored.add("tests")

        collected: list[Path] = []
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            rel_parts = path.relative_to(root).parts
            if any(part in ignored or part.startswith(".") for part in rel_parts[:-1]):
                continue
            if path.name in _MANIFEST_NAMES:
                continue
            if path.suffix.lower() in {".py", ".xml", ".js"}:
                collected.append(path)
        return collected
