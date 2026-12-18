from __future__ import annotations

import pytest

from hdms.core.errors import ApiError
from hdms.domain.imports.parsers import parse_generic_csv, parse_qet_parts_list

# Образец — из qguide (attach/spec.png): pcs/psc/пусто в Unity, пустой Quantity, Unknown в Manufacturer
PARTS_LIST = """Textual description;Article number;Manufacturer;Quantity;Unity;Designation quantity;Supplier
Дополнительный контакт ДК-101;ДК-101;DEKraft;;;6;https://dek.ru
Зажим наборный ЗНИ-16мм2;YZN10-016-K03;IEK;3;psc;7;
Клемма пружинная КПИ 2в-1,5;YZN11-001-K04;IEK;14;psc;1;
Перемычка для КПИ-1,5мм2 2PIN;YZN11FBS-001-2P;IEK;1;pcs;1;
Провод ПВС 4х1,5 кв.мм белый;ПВС 4х1,5 кв.мм белый;Брэкс Брянск;25;m;2;
Оперативная память;DDR3L-1333/1600;Unknown;;;1;

"""


def test_qet_parts_list_sample_from_qguide() -> None:
    lines = parse_qet_parts_list(PARTS_LIST)
    assert [ln.mpn for ln in lines] == [
        "ДК-101",
        "YZN10-016-K03",
        "YZN11-001-K04",
        "YZN11FBS-001-2P",
        "ПВС 4х1,5 кв.мм белый",
        "DDR3L-1333/1600",
    ]
    assert [ln.quantity for ln in lines] == [6, 21, 14, 1, 50, 1]  # Quantity × Designation quantity
    assert [ln.uom for ln in lines] == [
        "шт",
        "шт",
        "шт",
        "шт",
        "м",
        "шт",
    ]  # psc/pcs/пусто → шт, m → м
    assert lines[5].manufacturer is None  # Unknown → не заполнен
    assert lines[0].row == 2


@pytest.mark.parametrize(
    ("header", "message"),
    [
        ("Textual description;Article number\n", "колонок"),
        ("", "Пустой"),
    ],
)
def test_qet_parts_list_rejects_bad_header(header: str, message: str) -> None:
    with pytest.raises(ApiError, match=message):
        parse_qet_parts_list(header)


def test_qet_parts_list_rejects_duplicates_and_bad_numbers() -> None:
    head = "Textual description;Article number;Manufacturer;Quantity;Unity;Designation quantity\n"
    with pytest.raises(ApiError, match="повторяется"):
        parse_qet_parts_list(
            head + "A;X-1;M;1;pcs;1\nB;X-1 ;M;1;pcs;1\n"
        )  # пробел внутри артикула не спасает
    with pytest.raises(ApiError, match="нечисловое"):
        parse_qet_parts_list(head + "A;X-1;M;много;pcs;1\n")
    with pytest.raises(ApiError, match="пустой Designation quantity"):
        parse_qet_parts_list(head + "A;X-1;M;1;pcs;\n")
    with pytest.raises(ApiError, match="неизвестная Unity"):
        parse_qet_parts_list(head + "A;X-1;M;1;kg;1\n")
    with pytest.raises(ApiError, match="пустой Article number"):
        parse_qet_parts_list(head + "A;;M;1;pcs;1\n")


def test_generic_csv_groups_by_parent() -> None:
    text = "parent_sku;child_sku;mpn;manufacturer;description;quantity;uom;ref_des\n"
    text += "GAA.GF.00534;GAD.32.00002;;;;4;;\n"
    text += "GAA.GF.00534;;17HS4401;Megatron;Двигатель;2;;M1,M2\n"
    text += "GAA.GF.00535;;Coupling-5mm;;;1;;\n"
    text += ";\n"
    parents = parse_generic_csv(text)
    assert [p.parent_sku for p in parents] == ["GAA.GF.00534", "GAA.GF.00535"]
    assert [ln.ref_des for ln in parents[0].lines] == [[], ["M1", "M2"]]
    with pytest.raises(ApiError, match="не задан parent_sku"):
        parse_generic_csv(text.splitlines()[0] + "\n;;X;;;1;;\n")
