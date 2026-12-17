"""Артикул ``xxY.zz.nnnnn`` (§4 ТЗ): маска, кириллические двойники, разбор."""

from __future__ import annotations

import re
from dataclasses import dataclass

from hdms.core.errors import ApiError
from hdms.db.models import ITEM_TYPES

SKU_RE = re.compile(
    r"^(?P<project>[A-Z]{2})(?P<type>[PADEBCG])\.(?P<group>[A-Z0-9]{2})\.(?P<seq>[0-9]{5})$"
)
PROJECT_RE = re.compile(r"^[A-Z]{2}$")
GROUP_RE = re.compile(r"^[A-Z0-9]{2}$")

#: кириллические символы, которые выглядят как латиница, и их латинские двойники (REQ-ART-01)
CYRILLIC_LOOKALIKES: dict[str, str] = {
    "А": "A",
    "В": "B",
    "С": "C",
    "Е": "E",
    "Н": "H",
    "К": "K",
    "М": "M",
    "О": "O",
    "Р": "P",
    "Т": "T",
    "Х": "X",
    "У": "Y",
    "І": "I",
    "Ј": "J",
    "Ν": "N",
    "Ѕ": "S",
    "Ζ": "Z",
    "а": "a",
    "в": "b",
    "с": "c",
    "е": "e",
    "о": "o",
    "р": "p",
    "х": "x",
    "у": "y",
    "к": "k",
    "м": "m",
    "т": "t",
    "н": "h",
}


@dataclass(frozen=True)
class SkuParts:
    project: str
    item_type: str
    group: str
    sequence_number: int

    def __str__(self) -> str:
        return f"{self.project}{self.item_type}.{self.group}.{self.sequence_number:05d}"


def cyrillic_chars(value: str) -> list[tuple[int, str, str]]:
    """[(позиция, символ, латинский двойник)] для кириллицы в значении."""
    found = []
    for idx, ch in enumerate(value):
        if ch in CYRILLIC_LOOKALIKES:
            found.append((idx, ch, CYRILLIC_LOOKALIKES[ch]))
        elif "А" <= ch <= "я" or ch in "Ёё":
            found.append((idx, ch, "?"))
    return found


def check_cyrillic(value: str, field: str) -> None:
    bad = cyrillic_chars(value)
    if bad:
        details = [
            f"символ {i + 1}: «{ch}» — кириллица, похожа на латинскую «{lat}»" for i, ch, lat in bad
        ]
        raise ApiError(422, "VALIDATION_ERROR", f"Поле {field} содержит кириллицу", details)


def validate_code(value: str, field: str, pattern: re.Pattern[str], hint: str) -> str:
    value = value.strip()
    check_cyrillic(value, field)
    if not pattern.match(value):
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            f"Поле {field} должно соответствовать маске {hint}",
            [f"{field}={value!r}"],
        )
    return value


def validate_sku(value: str) -> str:
    """Сырой артикул → нормализованный; ошибка 422 с указанием символа (REQ-ART-01)."""
    value = value.strip().upper()
    check_cyrillic(value, "sku")
    if not SKU_RE.match(value):
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            f"Артикул {value!r} не соответствует маске xxY.zz.nnnnn",
            [
                "формат: две заглавные латинские буквы, тип P/A/D/E/B/C/G, точка, "
                "группа из двух [A-Z0-9], точка, пять цифр"
            ],
        )
    return value


def parse_sku(value: str) -> SkuParts:
    m = SKU_RE.match(validate_sku(value))
    assert m is not None
    return SkuParts(m["project"], m["type"], m["group"], int(m["seq"]))


def validate_item_type(value: str) -> str:
    value = value.strip().upper()
    if value not in ITEM_TYPES:
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            f"Тип изделия {value!r} неизвестен",
            [f"допустимо: {', '.join(ITEM_TYPES)}"],
        )
    return value
