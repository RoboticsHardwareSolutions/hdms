"""Экспорт OpenAPI-схемы: ``python -m hdms.openapi [путь]`` (без пути — в stdout).

``task openapi`` пишет ``frontend/openapi.json``, из которого генерируется TypeScript-клиент.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from hdms.main import app


def export(path: Path | None = None) -> str:
    schema = app.openapi()
    text = json.dumps(schema, indent=2, ensure_ascii=False) + "\n"
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return text


def main(argv: list[str]) -> int:
    if len(argv) > 2:
        print("использование: python -m hdms.openapi [out.json]", file=sys.stderr)
        return 2
    out = Path(argv[1]) if len(argv) == 2 else None
    text = export(out)
    if out is None:
        sys.stdout.write(text)
    else:
        print(f"OpenAPI записан в {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
