"""Импорт составов (§8.1): dry-run, дифф, идемпотентность, атомарность, авторазрешение, parts list QET."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

pytestmark = pytest.mark.integration

AUTH = {"Authorization": "Bearer test-admin"}
ENG = {"Authorization": "Bearer eng-token"}

PARTS_LIST = """Textual description;Article number;Manufacturer;Quantity;Unity;Designation quantity;Supplier
Автомат ВА47-29 3P 16А;VA47-29-3P-16A;IEK;2;pcs;3;
Провод ПВС 4х1,5 кв.мм белый;ПВС 4х1,5 кв.мм белый;Брэкс Брянск;25;m;2;
Кронштейн двигателя;GAD.32.00000;;1;pcs;1;
"""


@pytest.fixture
def world(client: TestClient) -> dict[str, str]:
    client.post("/api/v1/projects", json={"project_code": "GA", "title": "GA"}, headers=AUTH)
    for t, g in (("D", "32"), ("A", "GF"), ("E", "AV")):
        client.post(
            "/api/v1/projects/GA/groups",
            json={"item_type": t, "group_code": g, "title": g},
            headers=AUTH,
        )
    client.post(
        "/api/v1/items",
        json={"project": "GA", "type": "D", "group": "32", "name": "Кронштейн"},
        headers=AUTH,
    )
    client.post(
        "/api/v1/items",
        json={"project": "GA", "type": "A", "group": "GF", "name": "Рама"},
        headers=AUTH,
    )
    client.post(
        "/api/v1/items",
        json={"project": "GA", "type": "E", "group": "AV", "name": "Схема шкафа"},
        headers=AUTH,
    )
    client.post(
        "/api/v1/components",
        json={"mpn": "ПВС 4х1,5 кв.мм белый", "description": "Провод ПВС", "uom": "м"},
        headers=AUTH,
    )
    return {"asm": "GAA.GF.00000", "det": "GAD.32.00000", "sch": "GAE.AV.00000"}


def _payload(sch: str, lines: list[dict], dry_run: bool = True) -> dict:
    return {
        "source_system": "ECAD",
        "tool": "test",
        "dry_run": dry_run,
        "assemblies": [{"parent_sku": sch, "lines": lines}],
    }


def test_dry_run_reports_diff_without_writing(
    client: TestClient, world: dict[str, str], session: Session
) -> None:
    body = _payload(
        world["sch"],
        [
            {
                "mpn": "VA47-29-3P-16A",
                "description": "Автомат",
                "manufacturer": "IEK",
                "quantity": 6,
                "uom": "шт",
            },
            {"mpn": "ПВС 4х1,5 кв.мм белый", "quantity": 50, "uom": "м"},
            {"child_sku": world["det"], "quantity": 1},
        ],
    )
    r = client.post("/api/v1/import", json=body, headers=AUTH)
    assert r.status_code == 200, r.text
    rep = r.json()
    assert rep["ok"]
    assert rep["dry_run"]
    parent = rep["parents"][0]
    assert parent["action"] == "created"
    assert len(parent["changes"]) == 3
    assert all(c["kind"] == "added" for c in parent["changes"])
    assert [c["mpn"] for c in rep["new_components"]] == ["VA47-29-3P-16A"]
    assert (
        session.execute(text("SELECT count(*) FROM item_revision")).scalar_one() == 0
    )  # dry-run ничего не пишет
    assert (
        session.execute(
            text("SELECT count(*) FROM component WHERE mpn = 'VA47-29-3P-16A'")
        ).scalar_one()
        == 0
    )


def test_apply_creates_draft_and_is_idempotent(client: TestClient, world: dict[str, str]) -> None:
    lines = [
        {"mpn": "VA47-29-3P-16A", "description": "Автомат", "manufacturer": "IEK", "quantity": 6},
        {"mpn": "ПВС 4х1,5 кв.мм белый", "quantity": 50, "uom": "м"},
    ]
    r = client.post(
        "/api/v1/import", json=_payload(world["sch"], lines, dry_run=False), headers=AUTH
    )
    assert r.status_code == 200, r.text
    rep = r.json()
    assert rep["parents"][0]["action"] == "created:01"
    comp = client.get("/api/v1/components/VA47-29-3P-16A", headers=AUTH).json()
    assert comp["description"] == "Автомат"
    assert comp["manufacturer"] == "IEK"
    assert comp["uom"] == "шт"
    detail = client.get(f"/api/v1/items/{world['sch']}/revisions/01", headers=AUTH).json()
    assert sorted((ln["mpn"], ln["quantity"]) for ln in detail["lines"]) == [
        ("VA47-29-3P-16A", 6.0),
        ("ПВС 4Х1,5 КВ.ММ БЕЛЫЙ", 50.0),
    ]
    assert all(ln["source_system"] == "ECAD" for ln in detail["lines"])
    # повторный импорт — «без изменений», ревизия не дублируется (REQ-IMP-04, REQ-IMP-10)
    r = client.post(
        "/api/v1/import", json=_payload(world["sch"], lines, dry_run=False), headers=AUTH
    )
    assert r.json()["parents"][0]["action"] == "unchanged"
    assert len(client.get(f"/api/v1/items/{world['sch']}/revisions", headers=AUTH).json()) == 1
    # изменившееся количество — обновление черновика того же источника
    r = client.post(
        "/api/v1/import",
        json=_payload(world["sch"], [{**lines[0], "quantity": 7}, lines[1]], dry_run=False),
        headers=AUTH,
    )
    assert r.json()["parents"][0]["action"] == "updated:01"
    assert [c["kind"] for c in r.json()["parents"][0]["changes"]] == ["qty"]
    # MANUAL-позиции не трогаются (REQ-IMP-04)
    client.put(
        f"/api/v1/items/{world['sch']}/revisions/01/lines",
        json=[{"child_sku": world["det"], "quantity": 2}],
        headers=AUTH,
    )
    client.post("/api/v1/import", json=_payload(world["sch"], lines, dry_run=False), headers=AUTH)
    detail = client.get(f"/api/v1/items/{world['sch']}/revisions/01", headers=AUTH).json()
    assert sorted(ln["source_system"] for ln in detail["lines"]) == ["ECAD", "ECAD", "MANUAL"]


def test_errors_block_whole_import_atomically(
    client: TestClient, world: dict[str, str], session: Session
) -> None:
    good = {"mpn": "VA47-29-3P-16A", "description": "Автомат", "quantity": 1}
    body = {
        "source_system": "ECAD",
        "dry_run": False,
        "assemblies": [
            {"parent_sku": world["sch"], "lines": [good]},
            {
                "parent_sku": world["asm"],
                "lines": [
                    {"mpn": "NOPE-unknown", "quantity": 1},
                    {"child_sku": "GAС.BN.00007", "quantity": 1},
                ],
            },
        ],
    }
    r = client.post("/api/v1/import", json=body, headers=AUTH)
    assert r.status_code == 422
    assert r.json()["code"] == "IMPORT_FAILED"
    assert any("«С»" in d for d in r.json()["details"])
    assert (
        session.execute(text("SELECT count(*) FROM item_revision")).scalar_one() == 0
    )  # ничего не применено
    assert (
        session.execute(
            text("SELECT count(*) FROM component WHERE mpn = 'VA47-29-3P-16A'")
        ).scalar_one()
        == 0
    )


@pytest.mark.parametrize(
    ("line", "fragment"),
    [
        (
            {"mpn": "UNKNOWN-WIRE", "quantity": 1, "uom": "м"},
            "не найден в каталоге",
        ),  # материалы не создаются сами
        ({"mpn": "ПВС 4х1,5 кв.мм белый", "quantity": 1, "uom": "шт"}, "≠ единице потомка"),
        ({"child_sku": "GAE.ZZ.00001", "quantity": 1}, "не найден"),
        ({"mpn": "GAE.ZZ.00001", "quantity": 1}, "совпадает с маской"),  # Article number по маске
        ({"mpn": "GAС.AV.00001", "quantity": 1}, "кириллицу"),  # маска, набранная кириллицей
        ({"child_sku": "GAD.32.00000", "quantity": 1, "ref_des": ["R1"]}, ""),
    ],
)
def test_line_errors_are_reported_in_dry_run(
    client: TestClient, world: dict[str, str], line: dict, fragment: str
) -> None:
    lines = [line] + (
        [{"child_sku": "GAD.32.00000", "quantity": 1, "ref_des": ["R1"]}] if not fragment else []
    )
    r = client.post("/api/v1/import", json=_payload(world["sch"], lines), headers=AUTH)
    assert r.status_code == 200
    assert r.json()["ok"] is False
    assert any(fragment in e for e in r.json()["parents"][0]["errors"])


def test_qet_parts_list_file_import(client: TestClient, world: dict[str, str]) -> None:
    r = client.post(
        "/api/v1/import/qet/file",
        files={"file": ("parts list_шкаф.csv", PARTS_LIST.encode("utf-8-sig"), "text/csv")},
        data={"parent_sku": world["sch"], "dry_run": "true"},
        headers=AUTH,
    )
    assert r.status_code == 200, r.text
    parent = r.json()["parents"][0]
    assert parent["action"] == "created"
    assert len(parent["changes"]) == 3
    qty = {c["key"]: c["after"] for c in parent["changes"]}
    assert qty["VA47-29-3P-16A"] == "6"
    assert qty["ПВС 4Х1,5 КВ.ММ БЕЛЫЙ"] == "50"
    assert r.json()["source_file"] == "parts list_шкаф.csv"
    # применение
    r = client.post(
        "/api/v1/import/qet/file",
        files={"file": ("parts list_шкаф.csv", PARTS_LIST.encode("utf-8-sig"), "text/csv")},
        data={"parent_sku": world["sch"], "dry_run": "false"},
        headers=AUTH,
    )
    assert r.json()["parents"][0]["action"] == "created:01"
    # Article number по маске артикула — своё изделие, а не новый компонент каталога (REQ-IMP-08, п. 1)
    assert "GAD.32.00000" not in {c["mpn"] for c in r.json()["new_components"]}
    assert client.get("/api/v1/components/GAD.32.00000", headers=AUTH).status_code == 404


def test_generic_csv_and_role_checks(
    client: TestClient, world: dict[str, str], engineer_client: TestClient
) -> None:
    csv_text = "parent_sku;child_sku;mpn;manufacturer;description;quantity;uom;ref_des\n"
    csv_text += (
        f"{world['asm']};{world['det']};;;;4;;\n{world['asm']};;17HS4401;;Двигатель;2;;M1,M2\n"
    )
    r = engineer_client.post(
        "/api/v1/import/csv",
        files={"file": ("lines.csv", csv_text.encode(), "text/csv")},
        data={"source_system": "MCAD", "dry_run": "false"},
        headers=ENG,
    )
    assert r.status_code == 200, r.text
    assert r.json()["parents"][0]["action"] == "created:01"
    assert (
        client.get("/api/v1/components/17HS4401", headers=AUTH).json()["description"] == "Двигатель"
    )
    assert (
        engineer_client.post(
            "/api/v1/import/csv",
            files={"file": ("l.csv", csv_text.encode())},
            data={"source_system": "XXX"},
            headers=ENG,
        ).status_code
        == 422
    )
    r = client.post(
        "/api/v1/import",
        json={
            "source_system": "ECAD",
            "assemblies": [{"parent_sku": "GAE.AV.00000", "lines": [{"mpn": "X", "quantity": 1}]}],
        },
        headers={},
    )
    assert r.status_code == 401


def test_cycle_across_imported_parents_is_detected(
    client: TestClient, world: dict[str, str]
) -> None:
    client.post(
        "/api/v1/items",
        json={"project": "GA", "type": "A", "group": "GF", "name": "Привод"},
        headers=AUTH,
    )
    body = {
        "source_system": "GENERIC",
        "dry_run": True,
        "assemblies": [
            {"parent_sku": world["asm"], "lines": [{"child_sku": "GAA.GF.00001", "quantity": 1}]},
            {"parent_sku": "GAA.GF.00001", "lines": [{"child_sku": world["asm"], "quantity": 1}]},
        ],
    }
    r = client.post("/api/v1/import", json=body, headers=AUTH)
    assert r.json()["ok"] is False
    assert any("цикл" in e for e in r.json()["parents"][0]["errors"])


def _board(client: TestClient, name: str, **fields: object) -> dict:
    """Изделие типа B в проекте GA (проект и группа «Платы» заводятся при первом вызове)."""
    client.post("/api/v1/projects", json={"project_code": "GA", "title": "GA"}, headers=AUTH)
    client.post(
        "/api/v1/projects/GA/groups",
        json={"item_type": "B", "group_code": "ZY", "title": "Платы"},
        headers=AUTH,
    )
    r = client.post(
        "/api/v1/items",
        json={"project": "GA", "type": "B", "group": "ZY", "name": name, **fields},
        headers=AUTH,
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_eskd_designation_is_canonical_unique_and_searchable(client: TestClient) -> None:
    """«Обозначение ЕСКД»: каноническая форма, уникальность при создании и правке, поиск, журнал."""
    board = _board(client, "PGV PCB", designation="  3111.10010.000 ")
    assert board["designation"] == "3111.10010.000"
    found = client.get("/api/v1/items", params={"q": "10010"}, headers=AUTH).json()
    assert [i["sku"] for i in found["items"]] == [board["sku"]]
    other = _board(client, "Плата ТОФ")
    # одно обозначение — одно изделие, независимо от регистра и пробелов
    r = client.post(
        "/api/v1/items",
        json={
            "project": "GA",
            "type": "B",
            "group": "ZY",
            "name": "дубль",
            "designation": " 3111.10010.000",
        },
        headers=AUTH,
    )
    assert r.status_code == 409
    r = client.patch(
        f"/api/v1/items/{other['sku']}", json={"designation": "3111.10010.000"}, headers=AUTH
    )
    assert r.status_code == 409
    # повторно своё обозначение сохраняется; чужое — присваивается и попадает в журнал; null — снять
    r = client.patch(
        f"/api/v1/items/{board['sku']}",
        json={"name": "PGV PCB", "designation": "3111.10010.000"},
        headers=AUTH,
    )
    assert r.status_code == 200
    assert r.json()["designation"] == "3111.10010.000"
    r = client.patch(
        f"/api/v1/items/{other['sku']}", json={"designation": "3111.10022.000"}, headers=AUTH
    )
    assert r.json()["designation"] == "3111.10022.000"
    audit = client.get(f"/api/v1/items/{other['sku']}/audit", headers=AUTH).json()
    assert audit[0]["action"] == "update"
    assert audit[0]["payload"]["after"]["designation"] == "3111.10022.000"
    r = client.patch(f"/api/v1/items/{other['sku']}", json={"designation": None}, headers=AUTH)
    assert r.status_code == 200
    assert r.json()["designation"] is None
    assert r.json()["name"] == "Плата ТОФ"  # остальные поля не тронуты


def test_own_item_resolved_by_eskd_designation(client: TestClient, world: dict[str, str]) -> None:
    """REQ-IMP-08, п. 1а: обозначение ЕСКД изделия реестра → его артикул, а не компонент каталога."""
    board = _board(client, "PGV PCB", designation="3111.10010.000")
    client.post(
        "/api/v1/items",
        json={
            "project": "GA",
            "type": "D",
            "group": "32",
            "name": "Деталь",
            "designation": "3111.20001.000",
        },
        headers=AUTH,
    )
    lines = [
        {"mpn": "3111.10010.000", "description": "PGV PCB", "quantity": 1},  # плата по обозначению
        {"mpn": "PLC-XL-01", "description": "BareMetal PLC XL", "quantity": 1},
    ]
    rep = client.post("/api/v1/import", json=_payload(world["sch"], lines), headers=AUTH).json()
    assert rep["ok"], rep["parents"][0]["errors"]
    assert {c["key"] for c in rep["parents"][0]["changes"]} == {board["sku"], "PLC-XL-01"}
    assert [c["mpn"] for c in rep["new_components"]] == [
        "PLC-XL-01"
    ]  # плата — не компонент каталога
    client.post("/api/v1/import", json=_payload(world["sch"], lines, dry_run=False), headers=AUTH)
    detail = client.get(f"/api/v1/items/{world['sch']}/revisions/01", headers=AUTH).json()
    line = next(ln for ln in detail["lines"] if ln["child_sku"] == board["sku"])
    assert line["child_type"] == "B"
    assert client.get("/api/v1/components/3111.10010.000", headers=AUTH).status_code == 404
    # иерархия та же, что для артикула: D под платой B не допускается (REQ-ART-06)
    rep = client.post(
        "/api/v1/import",
        json=_payload(board["sku"], [{"mpn": "3111.20001.000", "quantity": 1}]),
        headers=AUTH,
    ).json()
    assert rep["ok"] is False
    assert any("REQ-ART-06" in e for e in rep["parents"][0]["errors"])


def test_designation_of_deleted_item_is_an_error(client: TestClient, world: dict[str, str]) -> None:
    """Изделие по обозначению удалено — ошибка импорта, а не тихо созданный компонент каталога."""
    board = _board(client, "Плата старая", designation="3111.30001.000")
    assert client.delete(f"/api/v1/items/{board['sku']}", headers=AUTH).status_code == 204
    r = client.post(
        "/api/v1/import",
        json=_payload(world["sch"], [{"mpn": "3111.30001.000", "quantity": 1}]),
        headers=AUTH,
    )
    assert r.status_code == 200
    assert r.json()["ok"] is False
    assert "удалён" in r.json()["parents"][0]["errors"][0]


def test_unknown_mpn_placeholder_is_warned_not_blocked(
    client: TestClient, world: dict[str, str]
) -> None:
    """Заглушка «Unknown…» вместо MPN: позиция импортируется, отчёт предупреждает UNKNOWN_MPN."""
    lines = [
        {"mpn": "JST-XH-4", "description": "JST XH2.54", "quantity": 2},
        {"mpn": "Unknown 1", "description": "Клемма", "quantity": 5},
        {"mpn": "UNKNOWN43958072984234398", "description": "DIN-рейка", "quantity": 1},
    ]
    r = client.post(
        "/api/v1/import", json=_payload(world["sch"], lines, dry_run=False), headers=AUTH
    )
    assert r.status_code == 200, r.text
    assert r.json()["ok"]
    warnings = r.json()["parents"][0]["warnings"]
    assert len(warnings) == 1
    assert warnings[0].startswith("UNKNOWN_MPN")
    assert "строки 2, 3" in warnings[0]
    # предупреждение остаётся и при повторном импорте, когда заглушки уже лежат в каталоге
    r = client.post("/api/v1/import", json=_payload(world["sch"], lines), headers=AUTH)
    assert r.json()["parents"][0]["action"] == "unchanged"
    assert r.json()["parents"][0]["warnings"] == warnings


def test_sku_in_article_number_resolves_to_own_item(
    client: TestClient, world: dict[str, str]
) -> None:
    """REQ-IMP-08, п. 1: Article number по маске — своё изделие, а не новый компонент каталога."""
    parts = PARTS_LIST.replace("GAD.32.00000", "gad.32.00000")  # регистр источника не важен
    r = client.post(
        "/api/v1/import/qet/file",
        files={"file": ("parts list_шкаф.csv", parts.encode("utf-8-sig"), "text/csv")},
        data={"parent_sku": world["sch"], "dry_run": "false"},
        headers=AUTH,
    )
    assert r.status_code == 200, r.text
    assert r.json()["parents"][0]["action"] == "created:01"
    assert "GAD.32.00000" not in {c["mpn"] for c in r.json()["new_components"]}
    detail = client.get(f"/api/v1/items/{world['sch']}/revisions/01", headers=AUTH).json()
    assert any(ln["child_sku"] == world["det"] for ln in detail["lines"])


def test_mcad_marking_and_product_code(client: TestClient, world: dict[str, str]) -> None:
    """КОМПАС: «Обозначение» покупного не по маске не мешает разрешению по «Коду продукции»;
    обозначение без артикула, обозначения ЕСКД и кода — ошибка (REQ-IMP-KOM-03)."""
    body = {
        "source_system": "MCAD",
        "dry_run": True,
        "assemblies": [
            {
                "parent_sku": world["asm"],
                "lines": [
                    {
                        "child_sku": "Болт М6х20",
                        "mpn": "DIN 912 M6x20",
                        "description": "Болт",
                        "quantity": 4,
                    },
                    {"child_sku": "3111.99999.000", "description": "Сборка", "quantity": 1},
                ],
            }
        ],
    }
    r = client.post("/api/v1/import", json=body, headers=AUTH)
    assert r.status_code == 200, r.text
    rep = r.json()
    assert rep["ok"] is False
    errors = rep["parents"][0]["errors"]
    assert len(errors) == 1
    assert "3111.99999.000" in errors[0]  # обозначение не разрешено — ошибка с номером строки
    assert "не найдено" in errors[0]
    assert [c["mpn"] for c in rep["new_components"]] == ["DIN 912 M6X20"]


def test_sku_like_code_of_unregistered_project_resolves_as_mpn(
    client: TestClient, world: dict[str, str]
) -> None:
    """REQ-IMP-08, п. 1б: RHP.BP.00131 — чужой код вида артикула, проект RH не ведётся в системе
    → MPN с предупреждением; в зарегистрированном проекте такое обозначение — ошибка (см. выше)."""
    lines = [{"mpn": "RHP.BP.00131", "description": "BareMetal PLC XL", "quantity": 1}]
    r = client.post("/api/v1/import", json=_payload(world["sch"], lines), headers=AUTH)
    assert r.status_code == 200, r.text
    rep = r.json()
    assert rep["ok"]
    assert [c["mpn"] for c in rep["new_components"]] == ["RHP.BP.00131"]
    assert len(rep["parents"][0]["warnings"]) == 1
    warning = rep["parents"][0]["warnings"][0]
    assert warning.startswith("SKU_LIKE_MPN")
    assert "проект RH не зарегистрирован" in warning


def test_assembly_is_allowed_in_schematic(client: TestClient, world: dict[str, str]) -> None:
    """REQ-ART-06: сборка A допустима в составе электрики E — схема ссылается на узел с обозначением."""
    body = _payload(world["sch"], [{"child_sku": world["asm"], "quantity": 1}])
    rep = client.post("/api/v1/import", json=body, headers=AUTH).json()
    assert rep["ok"], rep["parents"][0]["errors"]
    assert [c["key"] for c in rep["parents"][0]["changes"]] == [world["asm"]]


@pytest.mark.parametrize("typo", ["GAB.ZY.0001", "GAB.ZY.000001", "GAX.ZY.00001"])
def test_sku_typo_is_warned_not_blocked(
    client: TestClient, world: dict[str, str], typo: str
) -> None:
    """REQ-IMP-08, п. 2а: обозначение похоже на артикул, но нарушает маску, — неоднозначно
    (может быть MPN такого вида): позиция импортируется, отчёт предупреждает SKU_LIKE_MPN."""
    lines = [
        {"mpn": "DIN.912.M3X10", "description": "Винт", "quantity": 1},  # на артикул не похож
        {"mpn": typo, "quantity": 1},
    ]
    rep = client.post("/api/v1/import", json=_payload(world["sch"], lines), headers=AUTH).json()
    assert rep["ok"], rep["parents"][0]["errors"]
    assert sorted(c["mpn"] for c in rep["new_components"]) == sorted(["DIN.912.M3X10", typo])
    warnings = rep["parents"][0]["warnings"]
    assert len(warnings) == 1
    assert warnings[0].startswith("SKU_LIKE_MPN")
    assert typo in warnings[0]
    assert "не соответствует маске" in warnings[0]


def test_sku_shaped_designation_resolves_to_registry_item(
    client: TestClient, world: dict[str, str]
) -> None:
    """П. 1а проверяется раньше п. 1 и 1б: код вида артикула в обозначении ЕСКД изделия
    (BareMetal PLC XL — RHP.BP.00131) ведёт на изделие реестра без предупреждения."""
    plc = _board(client, "BareMetal PLC XL", designation="RHP.BP.00131")
    old = _board(client, "Плата прежняя", designation="GAB.ZY.00007")  # артикула …00007 нет
    lines = [{"mpn": "RHP.BP.00131", "quantity": 1}, {"mpn": "GAB.ZY.00007", "quantity": 1}]
    rep = client.post("/api/v1/import", json=_payload(world["sch"], lines), headers=AUTH).json()
    assert rep["ok"], rep["parents"][0]["errors"]
    assert {c["key"] for c in rep["parents"][0]["changes"]} == {plc["sku"], old["sku"]}
    assert rep["parents"][0]["warnings"] == []
    assert rep["new_components"] == []
