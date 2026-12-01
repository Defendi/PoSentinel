"""Contratos e utilitários compartilhados dos extratores determinísticos Odoo."""

from pathlib import Path
from typing import Protocol

from posentinel.models.audit import ExtractedTerm


class TermExtractor(Protocol):
    """Protocolo para extratores de termos traduzíveis de arquivos-fonte Odoo."""

    def extract(
        self,
        file_path: Path,
        module_name: str,
        module_root: Path | None = None,
    ) -> list[ExtractedTerm]:
        """Extrai termos traduzíveis de um arquivo-fonte de forma determinística."""
        ...


def normalize_term(text: str) -> str:
    """Normaliza quebras de linha (CRLF/CR -> LF) preservando espaços e caixa."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def is_translatable_text(text: str) -> bool:
    """Verifica se uma string contém conteúdo traduzível não trivial."""
    stripped = text.strip()
    if not stripped:
        return False
    return not stripped.isdigit()


def relative_source_path(file_path: Path, module_root: Path | None) -> str:
    """Retorna o caminho relativo ao módulo quando possível, em formato POSIX."""
    if module_root is not None:
        try:
            return file_path.relative_to(module_root).as_posix()
        except ValueError:
            pass
    return file_path.as_posix()
