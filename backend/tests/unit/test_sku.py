from __future__ import annotations

import pytest

from hdms.core.errors import ApiError
from hdms.domain.registry.sku import cyrillic_chars, parse_sku, validate_sku


def test_valid_sku_is_normalized_and_parsed() -> None:
    assert validate_sku(" gad.32.00002 ") == "GAD.32.00002"
    parts = parse_sku("GAD.32.00002")
    assert (parts.project, parts.item_type, parts.group, parts.sequence_number) == (
        "GA",
        "D",
        "32",
        2,
    )


def test_cyrillic_twin_is_rejected_with_symbol_name() -> None:
    # §14, шаг 4: GAС.BN.00007 — «С» кириллическая
    with pytest.raises(ApiError) as exc:
        validate_sku("GAС.BN.00007")
    assert exc.value.status_code == 422
    assert exc.value.code == "VALIDATION_ERROR"
    assert "кириллицу" in exc.value.message
    assert any("«С»" in d and "«C»" in d for d in exc.value.details)


def test_cyrillic_chars_positions() -> None:
    assert cyrillic_chars("GAВ.32.00002")[0][1] == "В"
    assert cyrillic_chars("GAD.32.00002") == []


@pytest.mark.parametrize("value", ["GAD.32.2", "GAX.32.00002", "GA.D.32.00002", "GAD.32.00000x"])
def test_mask_violations(value: str) -> None:
    with pytest.raises(ApiError, match="маске"):
        validate_sku(value)
