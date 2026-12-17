"""Обход сборки, агрегация экземпляров, отчёт об ошибках и полезная нагрузка
для POST /api/v1/import.

Воспроизводит эталонную логику Приложения B ТЗ. Ничего не знает о COM: все обращения к деталям
идут через интерфейс :class:`KompasApi`, что позволяет тестировать обход по :class:`FakePart`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

PROP_REFDES = "Поз. обозначение"
PROP_MATERIAL_QTY = "Количество материала"
PROP_PRODUCT_CODE = "Код продукции"


class KompasApi(Protocol):
    """Что сборке нужно знать о деталях.

    Реализации: KompasComApi (Windows), FakeKompasApi (тесты).
    """

    def name(self, part: Any) -> str: ...
    def children(self, part: Any) -> list[Any]: ...
    def is_assembly(self, part: Any) -> bool: ...
    def is_excluded(self, part: Any) -> bool: ...
    def marking(self, part: Any) -> str: ...
    def product_code(self, part: Any) -> str: ...
    def refdes(self, part: Any) -> str | None: ...
    def material_qty(self, part: Any) -> float | None: ...


def _new_line(marking: str, mpn: str, description: str) -> dict[str, Any]:
    return {
        "child_sku": marking or None,
        "mpn": mpn or None,
        "description": description,
        "quantity": 0,
        "ref_des": [],
        "material_quantities": [],
    }


def collect(top: Any, api: KompasApi) -> tuple[dict[str, list[dict[str, Any]]], list[str]]:
    """Рекурсивный обход активной сборки (REQ-IMP-KOM-01).

    Каждая подсборка — отдельный родитель со своим составом;
    одинаковые подсборки обрабатываются один раз
    (ключ — «Обозначение»). Экземпляры одного (обозначение, MPN) агрегируются (REQ-IMP-KOM-02).
    Компоненты без обозначения и без «Кода продукции» и нечисловое «Количество материала» —
    ошибки с путём
    в дереве (REQ-IMP-KOM-03): молча отбрасывать нельзя.
    """
    assemblies: dict[str, dict[tuple[str, str], dict[str, Any]]] = {}
    errors: list[str] = []

    def walk(part: Any, path: str) -> None:
        parent_sku = api.marking(part)
        if parent_sku in assemblies:
            return
        lines: dict[tuple[str, str], dict[str, Any]] = {}
        assemblies[parent_sku] = lines
        for child in api.children(part):
            if api.is_excluded(child):
                continue
            marking = api.marking(child)
            mpn = api.product_code(child)
            child_path = f"{path} / {api.name(child)}"
            if not marking and not mpn:
                errors.append(f"Нет ни обозначения, ни кода продукции: {child_path}")
                continue
            line = lines.setdefault((marking, mpn), _new_line(marking, mpn, api.name(child)))
            line["quantity"] += 1
            try:
                line["material_quantities"].append(api.material_qty(child))
            except ValueError:
                errors.append(f"Нечисловое «{PROP_MATERIAL_QTY}»: {child_path}")
            refdes = api.refdes(child)
            if refdes:
                line["ref_des"].append(refdes)
            if api.is_assembly(child):
                walk(child, child_path)

    walk(top, api.name(top))
    return {parent: list(lines.values()) for parent, lines in assemblies.items()}, errors


@dataclass
class ExportResult:
    source_file: str
    tool: str
    assemblies: dict[str, list[dict[str, Any]]]
    errors: list[str] = field(default_factory=list)

    @property
    def total_lines(self) -> int:
        return sum(len(lines) for lines in self.assemblies.values())


def build_payload(result: ExportResult, dry_run: bool) -> dict[str, Any]:
    """Тело POST /api/v1/import (§8.5), source_system = MCAD."""
    return {
        "source_system": "MCAD",
        "tool": result.tool,
        "source_file": result.source_file,
        "dry_run": dry_run,
        "assemblies": [
            {"parent_sku": parent, "lines": lines} for parent, lines in result.assemblies.items()
        ],
    }


# --- Тестовый двойник ---------------------------------------------------------------------
@dataclass
class FakePart:
    """Деталь или сборка для тестов: имя, обозначение, код продукции, свойства, дети."""

    name: str
    marking: str = ""
    product_code: str = ""
    is_assembly: bool = False
    excluded: bool = False
    refdes: str | None = None
    material_qty: float | str | None = None  # str — нечисловое значение → ValueError
    children: list[FakePart] = field(default_factory=list)


class FakeKompasApi:
    """Та же интерфейсная форма, что и у COM-обёрток, но поверх FakePart."""

    def name(self, part: FakePart) -> str:
        return part.name

    def children(self, part: FakePart) -> list[FakePart]:
        return list(part.children)

    def is_assembly(self, part: FakePart) -> bool:
        return part.is_assembly

    def is_excluded(self, part: FakePart) -> bool:
        return part.excluded

    def marking(self, part: FakePart) -> str:
        return part.marking.strip()

    def product_code(self, part: FakePart) -> str:
        return part.product_code.strip()

    def refdes(self, part: FakePart) -> str | None:
        return part.refdes

    def material_qty(self, part: FakePart) -> float | None:
        value = part.material_qty
        if value in (None, ""):
            return None
        if isinstance(value, str):
            return float(value.replace(",", "."))
        return float(value)
