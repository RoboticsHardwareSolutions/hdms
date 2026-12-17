"""Обход сборки по FakePart — сценарий приёмки ТЗ §14, шаг 5 (REQ-IMP-KOM-01…03)."""

from __future__ import annotations

from hdms_kompas_export.collect import (
    ExportResult,
    FakeKompasApi,
    FakePart,
    build_payload,
    collect,
)


def _frame() -> FakePart:
    screws = [FakePart(name="Винт", product_code="DIN 912 M3x10 A2") for _ in range(16)]
    return FakePart(
        name="GAA.GF.00534",
        marking="GAA.GF.00534",
        is_assembly=True,
        children=[
            *[FakePart(name="Кронштейн", marking="GAD.32.00002") for _ in range(4)],
            FakePart(name="Двигатель NEMA17", product_code="17HS4401", refdes="M1"),
            FakePart(name="Двигатель NEMA17", product_code="17HS4401", refdes="M2"),
            *screws,
            FakePart(name="Провод", product_code="Провод ПуГВ 0,75", material_qty=2.5),
            FakePart(name="Провод", product_code="Провод ПуГВ 0,75", material_qty=2.5),
            FakePart(name="Кронштейн (исключён)", marking="GAD.32.00009", excluded=True),
            FakePart(
                name="Подсборка привода",
                marking="GAA.GF.00535",
                is_assembly=True,
                children=[FakePart(name="Муфта", product_code="Coupling-5mm")],
            ),
        ],
    )


def test_collect_aggregates_instances_and_walks_subassemblies() -> None:
    api = FakeKompasApi()
    assemblies, errors = collect(_frame(), api)
    assert errors == []
    assert set(assemblies) == {"GAA.GF.00534", "GAA.GF.00535"}
    lines = {(line["child_sku"], line["mpn"]): line for line in assemblies["GAA.GF.00534"]}
    assert lines[("GAD.32.00002", None)]["quantity"] == 4
    motor = lines[(None, "17HS4401")]
    assert motor["quantity"] == 2
    assert motor["ref_des"] == ["M1", "M2"]
    assert lines[(None, "DIN 912 M3x10 A2")]["quantity"] == 16
    wire = lines[(None, "Провод ПуГВ 0,75")]
    assert wire["material_quantities"] == [2.5, 2.5]
    assert ("GAD.32.00009", None) not in lines  # исключённые из расчёта пропускаются
    assert assemblies["GAA.GF.00535"][0]["mpn"] == "Coupling-5mm"


def test_collect_reports_missing_marking_and_mpn() -> None:
    top = FakePart(name="A", marking="A", is_assembly=True, children=[FakePart(name="Заглушка")])
    assemblies, errors = collect(top, FakeKompasApi())
    assert assemblies["A"] == []
    assert errors == ["Нет ни обозначения, ни кода продукции: A / Заглушка"]


def test_collect_reports_non_numeric_material_quantity() -> None:
    top = FakePart(
        name="A",
        marking="A",
        is_assembly=True,
        children=[FakePart(name="Провод", product_code="Wire", material_qty="много")],
    )
    _, errors = collect(top, FakeKompasApi())
    assert errors == ["Нечисловое «Количество материала»: A / Провод"]


def test_build_payload_matches_import_contract() -> None:
    assemblies, errors = collect(_frame(), FakeKompasApi())
    result = ExportResult(
        source_file="GAA.GF.00534.a3d", tool="KOMPAS-3D", assemblies=assemblies, errors=errors
    )
    payload = build_payload(result, dry_run=True)
    assert payload["source_system"] == "MCAD"
    assert payload["dry_run"] is True
    assert payload["source_file"] == "GAA.GF.00534.a3d"
    assert payload["assemblies"][0]["parent_sku"] == "GAA.GF.00534"
    assert set(payload["assemblies"][0]["lines"][0]) == {
        "child_sku",
        "mpn",
        "description",
        "quantity",
        "ref_des",
        "material_quantities",
    }
    assert result.total_lines == 5 + 1
