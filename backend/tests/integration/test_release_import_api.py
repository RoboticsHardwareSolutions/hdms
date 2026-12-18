"""Импорт ревизии из релиза (REQ-IMP-09, 10, 11): по тегу публичного репозитория и архивом коммита.

Репозитории создаются локально во временном каталоге (git есть на dev-Mac и в CI) — сеть не нужна.
"""

from __future__ import annotations

import io
import subprocess
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration

AUTH = {"Authorization": "Bearer test-admin"}
BOM = (
    "Description,Comment,Designator,Footprint,Part,Alternative Part,Quantity\n\n"
    '"Battery","2998TR","BAT1","BAT_2998TR","2998TR","","1"\n'
    '"Capacitor","100nF","C1, C2","C_0603","CC0603JPX7R9BB104","","2"\n'
).encode("cp1251")
PARTS_LIST = "Textual description;Article number;Manufacturer;Quantity;Unity;Designation quantity\nАвтомат;VA47-29-3P-16A;IEK;2;pcs;3;\n"


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


def _repo(tmp: Path, files: dict[str, bytes], tag: str = "v0.1.0") -> Path:
    repo = tmp / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    for path, data in files.items():
        target = repo / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "add", ".")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "release")
    _git(repo, "tag", tag)
    return repo


def _zip(repo: Path) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for path in sorted(repo.rglob("*")):
            if path.is_file() and ".git" not in path.parts:
                zf.write(path, path.relative_to(repo).as_posix())
    return buf.getvalue()


@pytest.fixture
def world(client: TestClient) -> dict[str, str]:
    client.post("/api/v1/projects", json={"project_code": "GA", "title": "GA"}, headers=AUTH)
    for t, g in (("B", "ZY"), ("E", "AV")):
        client.post(
            "/api/v1/projects/GA/groups",
            json={"item_type": t, "group_code": g, "title": g},
            headers=AUTH,
        )
    return {}


def _item(client: TestClient, kind: str, group: str, repo: Path) -> str:
    r = client.post(
        "/api/v1/items",
        json={"project": "GA", "type": kind, "group": group, "name": "x", "repo_url": str(repo)},
        headers=AUTH,
    )
    return r.json()["sku"]


def test_altium_release_by_tag(client: TestClient, world: dict, tmp_path: Path) -> None:
    repo = _repo(
        tmp_path,
        {
            "doc/pcb/Bill of Materials-x.csv": BOM,
            "doc/pcb/board_options.txt": b"[board_options]\n    layers = 4\n    ext_bom = true\n",
            "doc/pcb/ext_bom.csv": b'"X1";"15EDGKNHG-3.5-16P";"";"";"1"\n',
            "doc/pcb/gerber/pcb.GTL": b"G04 empty*",
            "doc/drawing/x.step": b"STEP",
            "doc/pcb/Schematic Prints.PDF": b"%PDF",
            "hardware/x.prjpcb": b"x",
        },
        tag="v.0.1.2",
    )
    sku = _item(client, "B", "ZY", repo)
    commit = _git(repo, "rev-parse", "HEAD")

    r = client.post(
        "/api/v1/import/altium",
        json={"parent_sku": sku, "tag": "v.0.1.2", "dry_run": True},
        headers=AUTH,
    )
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["report"]["ok"]
    assert d["report"]["parents"][0]["action"] == "created"
    assert d["commit"] == commit
    assert len(d["files"]) == 6  # только doc/; hardware/ не берётся
    assert d["params"] == {
        "layers": 4,
        "ext_bom": True,
    }  # board_options.txt → params (REQ-IMP-ALT-05)
    assert (
        client.get(f"/api/v1/items/{sku}/revisions", headers=AUTH).json() == []
    )  # dry-run ничего не пишет

    r = client.post(
        "/api/v1/import/altium",
        json={"parent_sku": sku, "tag": "v.0.1.2", "dry_run": False},
        headers=AUTH,
    )
    assert r.json()["report"]["parents"][0]["action"] == "created:01"
    detail = client.get(f"/api/v1/items/{sku}/revisions/01", headers=AUTH).json()
    rev = detail["revision"]
    assert rev["source_tag"] == "v.0.1.2"
    assert rev["source_commit"] == commit
    assert rev["params"] == {"layers": 4, "ext_bom": True}
    assert rev["status"] == "In_Development"  # тег ≠ утверждение (REQ-IMP-11)
    roles = {f["file_name"]: f["file_role"] for f in detail["files"]}
    assert roles["doc/pcb/gerber/pcb.GTL"] == "pcb"
    assert roles["doc/drawing/x.step"] == "model"
    assert roles["doc/pcb/Schematic Prints.PDF"] == "pcb"
    assert "doc/pcb/ext_bom.csv" in roles  # только файл, в состав не идёт (REQ-IMP-ALT-06)
    assert [(ln["mpn"], ln["quantity"]) for ln in detail["lines"]] == [
        ("2998TR", 1.0),
        ("CC0603JPX7R9BB104", 2.0),
    ]
    assert all(ln["source_system"] == "PCB" for ln in detail["lines"])
    # повтор того же тега — без изменений, вторая ревизия не создаётся (REQ-IMP-10)
    r = client.post(
        "/api/v1/import/altium",
        json={"parent_sku": sku, "tag": "v.0.1.2", "dry_run": False},
        headers=AUTH,
    )
    assert r.json()["report"]["parents"][0]["action"] == "unchanged:01"
    assert len(client.get(f"/api/v1/items/{sku}/revisions", headers=AUTH).json()) == 1


def test_qet_release_and_archive(client: TestClient, world: dict, tmp_path: Path) -> None:
    repo = _repo(
        tmp_path,
        {
            "doc/parts list_шкаф.csv": PARTS_LIST.encode("utf-8"),
            "doc/шкаф.pdf": b"%PDF",
            "doc/schematic_previews/1.png": b"PNG",
        },
    )
    sku = _item(client, "E", "AV", repo)
    commit = _git(repo, "rev-parse", "HEAD")
    r = client.post(
        "/api/v1/import/qet",
        json={"parent_sku": sku, "tag": "v0.1.0", "dry_run": False},
        headers=AUTH,
    )
    assert r.status_code == 200, r.text
    assert r.json()["report"]["parents"][0]["action"] == "created:01"
    assert r.json()["commit"] == commit
    detail = client.get(f"/api/v1/items/{sku}/revisions/01", headers=AUTH).json()
    assert [(ln["mpn"], ln["quantity"], ln["uom"]) for ln in detail["lines"]] == [
        ("VA47-29-3P-16A", 6.0, "шт")
    ]
    assert {f["file_role"] for f in detail["files"]} == {"schematic", "other"}
    # другой тег при существующем черновике — конфликт
    _git(
        repo,
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@t",
        "commit",
        "-q",
        "--allow-empty",
        "-m",
        "next",
    )
    _git(repo, "tag", "v0.2.0")
    r = client.post(
        "/api/v1/import/qet",
        json={"parent_sku": sku, "tag": "v0.2.0", "dry_run": False},
        headers=AUTH,
    )
    assert r.status_code == 409
    # архив коммита: тот же тег → без изменений; новый предмет — создаётся
    sku2 = _item(client, "E", "AV", repo)
    r = client.post(
        "/api/v1/import/qet/archive",
        files={"archive": ("repo.zip", _zip(repo), "application/zip")},
        data={"parent_sku": sku2, "tag": "v0.1.0", "commit_sha": commit, "dry_run": "false"},
        headers=AUTH,
    )
    assert r.status_code == 200, r.text
    assert r.json()["report"]["parents"][0]["action"] == "created:01"
    assert r.json()["commit"] == commit


def test_release_import_validation(client: TestClient, world: dict, tmp_path: Path) -> None:
    repo = _repo(tmp_path, {"doc/parts list.csv": PARTS_LIST.encode()})
    sku = _item(client, "E", "AV", repo)
    no_repo = _item(client, "E", "AV", tmp_path / "missing")
    client.patch(f"/api/v1/items/{no_repo}", json={"repo_url": None}, headers=AUTH)
    board = _item(client, "B", "ZY", repo)
    assert (
        client.post(
            "/api/v1/import/qet",
            json={"parent_sku": sku, "tag": "release v0.1.0", "dry_run": True},
            headers=AUTH,
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/import/qet",
            json={"parent_sku": sku, "tag": "HW0.1.1", "dry_run": True},
            headers=AUTH,
        ).status_code
        == 422
    )
    r = client.post(
        "/api/v1/import/qet",
        json={"parent_sku": no_repo, "tag": "v0.1.0", "dry_run": True},
        headers=AUTH,
    )
    assert r.status_code == 422
    assert "repo_url" in r.json()["message"]
    r = client.post(
        "/api/v1/import/qet",
        json={"parent_sku": board, "tag": "v0.1.0", "dry_run": True},
        headers=AUTH,
    )
    assert r.status_code == 422  # E-релиз нельзя в плату
    assert "тип" in r.json()["message"]
    r = client.post(
        "/api/v1/import/altium",
        json={"parent_sku": board, "tag": "v0.1.0", "dry_run": True},
        headers=AUTH,
    )
    assert r.status_code == 422  # в релизе нет BOM
    assert "Bill of Materials" in r.json()["message"]
    r = client.post(
        "/api/v1/import/qet",
        json={"parent_sku": sku, "tag": "v9.9.9", "dry_run": True},
        headers=AUTH,
    )
    assert r.status_code == 502  # тега нет — ошибка доступа
    assert "Не удалось получить тег" in r.json()["message"]
