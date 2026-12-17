"""Живая проверка против КОМПАС-3D (только Windows VM): пропускается везде, где нет win32com."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

pytestmark = pytest.mark.kompas

GOLDEN = Path(__file__).resolve().parents[1] / "golden" / "GAA_GF_00534_demo.a3d"


def test_golden_assembly_export() -> None:
    pytest.importorskip("win32com", reason="нужна Windows VM с КОМПАС-3D")
    if not os.environ.get("KOMPAS_API"):
        pytest.skip("KOMPAS_API=1 — запускать в VM с открытым golden-сборкой в КОМПАС")
    if not GOLDEN.exists():
        pytest.skip(f"golden-сборка не создана: {GOLDEN}")
    from hdms_kompas_export.cli import gather

    result = gather()
    assert result.source_file.lower().endswith(".a3d")
    assert result.errors == []
    assert "GAA.GF.00534" in result.assemblies
    lines = {(line["child_sku"], line["mpn"]): line for line in result.assemblies["GAA.GF.00534"]}
    assert lines[(None, "17HS4401")]["ref_des"] == ["M1", "M2"]
    assert lines[(None, "Провод ПуГВ 0,75")]["material_quantities"] == [2.5, 2.5]
