from __future__ import annotations

import pytest

from hdms.core.errors import ApiError
from hdms.domain.imports.parsers import parse_altium_bom, parse_board_options

# Образец — doc/pcb/Bill of Materials-bmplc.csv из BareMetal-PLC-M (cp1251, запятая, пустая строка после заголовка)
BOM = (
    "Description,Comment,Designator,Footprint,Part,Alternative Part,Quantity\n"
    "\n"
    '"Battery","2998TR","BAT1","BAT_2998TR","2998TR","","1"\n'
    '"Piezoelectric Sounders","L-KLS3-SMT-09X1.8","BUZ1","SPKR_PKMCS0909E4000-R1","L-KLS3-SMT-09X1.8","PKMCS0909E4000-R1","1"\n'
    '"Capacitor","100nF","C1, C2, C3, C4","C_0603","CC0603JPX7R9BB104","","4"\n'
    '"Mounting Hole","M3","H1, H2, H3, H4","M3","","","4"\n'
    '"Mechanical","Keystone","MK1","MK-KEYSTONE","Keystone-5000","","1"\n'
    "Tantal Capacitor,150uF 16V,C33,TANTAL_TYPE_D,T491D157K016AT,TAJD157K016RNJ,1\n"
).encode("cp1251")


def test_altium_bom_sample() -> None:
    lines = parse_altium_bom(BOM)
    assert [ln.mpn for ln in lines] == [
        "2998TR",
        "L-KLS3-SMT-09X1.8",
        "CC0603JPX7R9BB104",
        "Keystone-5000",
        "T491D157K016AT",
    ]
    assert [ln.quantity for ln in lines] == [1, 1, 4, 1, 1]
    assert lines[2].ref_des == [
        "C1",
        "C2",
        "C3",
        "C4",
    ]  # Designator без крепёжных отверстий M3 (REQ-IMP-ALT-02)
    assert lines[1].analogs == ["PKMCS0909E4000-R1"]  # Alternative Part → аналоги (REQ-IMP-ALT-03)
    assert lines[0].attrs == {"Comment": "2998TR", "Footprint": "BAT_2998TR"}
    assert lines[4].attrs == {"Comment": "150uF 16V", "Footprint": "TANTAL_TYPE_D"}
    assert all(ln.uom == "шт" for ln in lines)  # изготовителя в BOM нет


@pytest.mark.parametrize(
    ("row", "fragment"),
    [
        (
            '"X","c","R1","F","P-1","","2"\n',
            "Quantity=2",
        ),  # Quantity ≠ числу Designator (REQ-IMP-ALT-04)
        ('"X","c","","F","P-1","","0"\n', "пустой Designator"),
        ('"X","c","R1","F","","","1"\n', "пустой Part"),
        ('"","c","R1","F","P-1","","1"\n', "пустой Description"),
        ('"X","c","R5","F","P-1","","1"\n"Y","c","R6","F","P-1","","1"\n', "повторяется"),
        ('"X","c","R1","F","P-1","","1"\n\n"Y","c","R2","F","P-2","","1"\n', "пустая строка"),
    ],
)
def test_altium_bom_errors(row: str, fragment: str) -> None:
    head = "Description,Comment,Designator,Footprint,Part,Alternative Part,Quantity\n\n"
    with pytest.raises(ApiError, match=fragment):
        parse_altium_bom((head + row).encode("cp1251"))


def test_board_options_toml() -> None:
    data = b'[board_options]\n    length = 95\n    layers = 4\n    type = "custom"\n    ext_bom = true\n'
    assert parse_board_options(data) == {
        "board_options": {"length": 95, "layers": 4, "type": "custom", "ext_bom": True}
    }
    with pytest.raises(ApiError, match="TOML"):
        parse_board_options(b"[board_options\n")
