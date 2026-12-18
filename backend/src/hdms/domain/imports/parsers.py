"""Парсеры источников в каноническую форму: parts list QET (§8.3) и универсальный CSV (§8.5)."""

from __future__ import annotations

import csv
import io
import re
from decimal import Decimal, InvalidOperation

from hdms.core.errors import ApiError
from hdms.domain.imports.models import ImportLine, ParentImport

QET_REQUIRED = (
    "Textual description",
    "Article number",
    "Manufacturer",
    "Quantity",
    "Unity",
    "Designation quantity",
)
QET_UNITY = {"": "шт", "PCS": "шт", "PSC": "шт", "ШТ": "шт", "M": "м", "М": "м"}
GENERIC_COLUMNS = (
    "parent_sku",
    "child_sku",
    "mpn",
    "manufacturer",
    "description",
    "quantity",
    "uom",
    "ref_des",
)


def _decimal(value: str, what: str, row: int) -> Decimal:
    try:
        number = Decimal(value.strip().replace(",", "."))
    except InvalidOperation as exc:
        raise ApiError(
            422, "VALIDATION_ERROR", f"Строка {row}: нечисловое «{what}»: {value!r}", [f"row {row}"]
        ) from exc
    if number <= 0:
        raise ApiError(
            422, "VALIDATION_ERROR", f"Строка {row}: «{what}» должен быть больше 0", [f"row {row}"]
        )
    return number


def _rows(text: str, delimiter: str) -> list[list[str]]:
    return list(csv.reader(io.StringIO(text.lstrip("﻿")), delimiter=delimiter, quotechar='"'))


def parse_qet_parts_list(text: str) -> list[ImportLine]:
    """`doc/parts list*.csv` (qguide): UTF-8, `;`, кавычки `"`, первая строка — заголовок.

    Строка = позиция, уже агрегированная по Article number; количество = Quantity (пусто → 1) ×
    Designation quantity, единица Unity (пусто/pcs/psc → шт, m → м);
    Manufacturer `Unknown` → не заполнен.
    """
    rows = _rows(text, ";")
    if not rows:
        raise ApiError(422, "VALIDATION_ERROR", "Пустой файл спецификации")
    index = {name.strip(): i for i, name in enumerate(rows[0]) if name.strip()}
    missing = [h for h in QET_REQUIRED if h not in index]
    if missing:
        raise ApiError(422, "VALIDATION_ERROR", "В спецификации нет обязательных колонок", missing)
    lines: list[ImportLine] = []
    seen: dict[str, int] = {}
    for row_no, row in enumerate(rows[1:], start=2):
        if not any(cell.strip() for cell in row):
            continue
        cells = {name: (row[i] if i < len(row) else "").strip() for name, i in index.items()}
        article = cells["Article number"]
        if not article:
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                f"Строка {row_no}: пустой Article number",
                [f"row {row_no}"],
            )
        if not cells["Textual description"]:
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                f"Строка {row_no}: пустой Textual description",
                [f"row {row_no}"],
            )
        key = article.replace(" ", "")
        if key in seen:
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                f"Строка {row_no}: Article number {article!r} повторяется "
                f"(первая — строка {seen[key]})",
                [f"row {row_no}"],
            )
        seen[key] = row_no
        desig_raw = cells["Designation quantity"]
        if not desig_raw:
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                f"Строка {row_no}: пустой Designation quantity",
                [f"row {row_no}"],
            )
        quantity = _decimal(cells["Quantity"] or "1", "Quantity", row_no) * _decimal(
            desig_raw, "Designation quantity", row_no
        )
        uom = QET_UNITY.get(cells["Unity"].upper())
        if uom is None:
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                f"Строка {row_no}: неизвестная Unity {cells['Unity']!r}",
                [f"row {row_no}"],
            )
        manufacturer = cells["Manufacturer"]
        lines.append(
            ImportLine(
                mpn=article,
                description=cells["Textual description"],
                manufacturer=None if manufacturer.upper() in ("", "UNKNOWN") else manufacturer,
                quantity=quantity,
                uom=uom,
                row=row_no,
            )
        )
    if not lines:
        raise ApiError(422, "VALIDATION_ERROR", "В спецификации нет позиций")
    return lines


def parse_generic_csv(text: str, parent_sku: str | None = None) -> list[ParentImport]:
    """CSV §8.5: `parent_sku; child_sku; mpn; manufacturer; description; quantity; uom; ref_des`."""
    rows = _rows(text, ";")
    if not rows:
        raise ApiError(422, "VALIDATION_ERROR", "Пустой файл")
    header = [cell.strip().lower() for cell in rows[0]]
    missing = [c for c in GENERIC_COLUMNS if c not in header]
    if missing:
        raise ApiError(422, "VALIDATION_ERROR", "В CSV нет колонок", missing)
    index = {name: i for i, name in enumerate(header)}
    parents: dict[str, ParentImport] = {}
    for row_no, row in enumerate(rows[1:], start=2):
        if not any(cell.strip() for cell in row):
            continue
        cells = {name: (row[i] if i < len(row) else "").strip() for name, i in index.items()}
        parent = cells["parent_sku"] or parent_sku or ""
        if not parent:
            raise ApiError(
                422, "VALIDATION_ERROR", f"Строка {row_no}: не задан parent_sku", [f"row {row_no}"]
            )
        line = ImportLine(
            child_sku=cells["child_sku"] or None,
            mpn=cells["mpn"] or None,
            manufacturer=cells["manufacturer"] or None,
            description=cells["description"] or None,
            quantity=_decimal(cells["quantity"] or "1", "quantity", row_no),
            uom=cells["uom"] or None,
            ref_des=[r.strip() for r in cells["ref_des"].split(",") if r.strip()],
            row=row_no,
        )
        parents.setdefault(parent, ParentImport(parent_sku=parent)).lines.append(line)
    if not parents:
        raise ApiError(422, "VALIDATION_ERROR", "В CSV нет позиций")
    return list(parents.values())


ALT_COLUMNS = (
    "Description",
    "Comment",
    "Designator",
    "Footprint",
    "Part",
    "Alternative Part",
    "Quantity",
)
ALT_OPTIONAL = ("JLCPCB Part",)  # есть не во всех проектах Altium
MOUNTING_HOLE = re.compile(r"^M[3-6]$", re.IGNORECASE)


def parse_altium_bom(data: bytes) -> list[ImportLine]:
    """`doc/pcb/Bill of Materials-*.csv` (REQ-IMP-ALT-01…04): cp1251, `,`, заданный набор колонок.

    Строки крепёжных отверстий (Footprint M3–M6) пропускаются. Позиция = Part; Designator → RefDes
    (Quantity обязан равняться числу Designator); Alternative Part → аналоги; Comment, Footprint,
    JLCPCB Part → атрибуты компонента. Один Part в разных строках — ошибка.
    """
    try:
        text = data.decode("cp1251")
    except UnicodeDecodeError as exc:
        raise ApiError(422, "VALIDATION_ERROR", "BOM Altium не читается как cp1251") from exc
    rows = _rows(text, ",")
    if not rows:
        raise ApiError(422, "VALIDATION_ERROR", "Пустой файл BOM")
    header = [cell.strip() for cell in rows[0]]
    index = {name: i for i, name in enumerate(header) if name}
    missing = [c for c in ALT_COLUMNS if c not in index]
    if missing:
        raise ApiError(422, "VALIDATION_ERROR", "В BOM нет колонок", missing)
    lines: list[ImportLine] = []
    seen: dict[str, int] = {}
    for row_no, row in enumerate(rows[1:], start=2):
        if not any(cell.strip() for cell in row):
            if row_no == 2:
                continue  # пустая строка сразу после заголовка допускается
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                f"Строка {row_no}: пустая строка в теле BOM",
                [f"row {row_no}"],
            )
        cells = {name: (row[i] if i < len(row) else "").strip() for name, i in index.items()}
        if MOUNTING_HOLE.match(cells["Footprint"]):
            continue
        for required in ("Part", "Description", "Designator"):
            if not cells[required]:
                raise ApiError(
                    422,
                    "VALIDATION_ERROR",
                    f"Строка {row_no}: пустой {required}",
                    [f"row {row_no}"],
                )
        designators = [d.strip() for d in cells["Designator"].split(",") if d.strip()]
        try:
            quantity = int(cells["Quantity"] or "0")
        except ValueError as exc:
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                f"Строка {row_no}: нечисловое Quantity {cells['Quantity']!r}",
            ) from exc
        if quantity != len(designators):
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                f"Строка {row_no}: Quantity={quantity} ≠ числу Designator "
                f"({len(designators)}) для {cells['Part']}",
                [f"row {row_no}"],
            )
        part = cells["Part"]
        if part in seen:
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                f"Строка {row_no}: Part {part!r} повторяется (первая — строка {seen[part]})",
                [f"row {row_no}"],
            )
        seen[part] = row_no
        attrs = {k: cells[k] for k in ("Comment", "Footprint", *ALT_OPTIONAL) if cells.get(k)}
        lines.append(
            ImportLine(
                mpn=part,
                description=cells["Description"],
                quantity=Decimal(quantity),
                uom="шт",
                ref_des=designators,
                analogs=[cells["Alternative Part"]] if cells["Alternative Part"] else [],
                attrs=attrs,
                row=row_no,
            )
        )
    if not lines:
        raise ApiError(422, "VALIDATION_ERROR", "В BOM нет позиций")
    return lines


def parse_board_options(data: bytes) -> dict[str, object]:
    """`doc/pcb/board_options.txt` (TOML, REQ-IMP-ALT-05) → параметры ревизии."""
    import tomllib

    try:
        return dict(tomllib.loads(data.decode("utf-8")))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise ApiError(
            422, "VALIDATION_ERROR", f"board_options.txt не читается как TOML: {exc}"
        ) from exc
