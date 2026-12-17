"""CLI: ``python -m hdms_kompas_export [--dry-run|--apply] [--out payload.json]``.

Цикл (см. README, «КОМПАС через Parallels»): правка на Mac → в VM с открытым КОМПАС:
``--dry-run --out payload.json`` → JSON смотрим, сохраняем как фикстуру для тестов сервера →
отправка dry-run в HDMS на Mac (PLM_API_URL — адрес шлюза Parallels) → отчёт сервера → правки.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from hdms_kompas_export.collect import ExportResult, build_payload, collect


def _api():  # type: ignore[no-untyped-def]
    if sys.platform != "win32":
        raise SystemExit("Выгрузка из КОМПАС запускается в Windows VM с установленным КОМПАС-3D")
    from hdms_kompas_export.api import KompasComApi

    return KompasComApi()


def gather() -> ExportResult:
    api = _api()
    top, source_file = api.top_part()
    assemblies, errors = collect(top, api)
    return ExportResult(
        source_file=source_file, tool=api.version(), assemblies=assemblies, errors=errors
    )


def send(payload: dict[str, Any]) -> Any:
    import requests

    url = os.environ.get("PLM_API_URL", "http://10.211.55.2:8000/api/v1/import")
    token = os.environ.get("PLM_TOKEN", "")
    resp = requests.post(
        url, json=payload, timeout=60, headers={"Authorization": f"Bearer {token}"}
    )
    resp.raise_for_status()
    return resp.json()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="hdms_kompas_export", description=__doc__.split("\n")[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="только отчёт сервера (по умолчанию)")
    mode.add_argument("--apply", action="store_true", help="после dry-run отправить с применением")
    parser.add_argument(
        "--out", type=Path, help="записать полезную нагрузку в JSON и выйти (без сети)"
    )
    args = parser.parse_args(argv)

    result = gather()
    if result.errors:
        print("Ошибки в модели:", file=sys.stderr)
        for err in result.errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    payload = build_payload(result, dry_run=not args.apply)
    if args.out:
        args.out.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        print(
            f"{result.source_file}: {len(result.assemblies)} сборок, "
            f"{result.total_lines} позиций → {args.out}"
        )
        return 0

    report = send(build_payload(result, dry_run=True))
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if args.apply and input("Применить? [y/N] ").strip().lower() == "y":
        print(json.dumps(send(build_payload(result, dry_run=False)), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
