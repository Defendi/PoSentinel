"""Modelos de domínio imutáveis do PoSentinel."""

from posentinel.models.audit import (
    ExtractedTerm,
    ModuleAuditSummary,
    SyncStatus,
    TermAuditItem,
    TermOccurrence,
    TermSource,
)
from posentinel.models.change import TranslationChange
from posentinel.models.entry import OdooMetadata, Severity, TranslationEntry
from posentinel.models.issue import Issue
from posentinel.models.result import ScanSummary

__all__ = [
    "ExtractedTerm",
    "Issue",
    "ModuleAuditSummary",
    "OdooMetadata",
    "ScanSummary",
    "Severity",
    "SyncStatus",
    "TermAuditItem",
    "TermOccurrence",
    "TermSource",
    "TranslationChange",
    "TranslationEntry",
]
