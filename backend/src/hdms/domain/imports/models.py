"""Каноническая форма импорта (§8.5) и отчёт (REQ-IMP-06)."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

SOURCES = ("MCAD", "ECAD", "PCB", "GENERIC")


@dataclass
class ImportLine:
    """Позиция до разрешения: child_sku и/или mpn."""

    child_sku: str | None = None
    mpn: str | None = None
    description: str | None = None
    manufacturer: str | None = None
    quantity: Decimal = Decimal(1)
    uom: str | None = None  # единица из источника; сверяется с потомком (REQ-DM-04)
    ref_des: list[str] = field(default_factory=list)
    material_quantities: list[Decimal | None] = field(default_factory=list)
    analogs: list[str] = field(default_factory=list)  # Alternative Part (Altium)
    attrs: dict[str, str] = field(default_factory=dict)  # Comment, Footprint, JLCPCB Part
    row: int | None = None  # номер строки в источнике (для отчёта)


@dataclass
class ParentImport:
    parent_sku: str
    lines: list[ImportLine] = field(default_factory=list)


@dataclass
class ImportError_:
    parent_sku: str | None
    message: str
    row: int | None = None


@dataclass
class LineChange:
    kind: str  # added | removed | qty | refdes
    key: str  # артикул или MPN
    before: str = ""
    after: str = ""


@dataclass
class ParentReport:
    parent_sku: str
    action: str  # created:NN | updated | unchanged
    changes: list[LineChange] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class ImportReport:
    dry_run: bool
    source_system: str
    source_file: str | None
    parents: list[ParentReport] = field(default_factory=list)
    new_components: list[dict[str, str]] = field(default_factory=list)
    errors: list[ImportError_] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors and not any(p.errors for p in self.parents)
