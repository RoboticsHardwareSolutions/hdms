"""COM-обёртки над КОМПАС-3D (API7). Импортируются только на Windows с установленным КОМПАС.

Все вызовы SDK вынесены сюда и сводятся к интерфейсу ``KompasApi`` из ``collect``.
Перед боем сверить с SDK используемой версии КОМПАС: имена свойств ``Part``
(``Marking``, ``Detail``,
``Excluded``, ``Parts``), чтение пользовательских свойств через IPropertyMng / IPropertyKeeper.
Исследование объектной модели удобно вести в VM:
``win32com.client.gencache.EnsureDispatch("KOMPAS.Application.7")``.
"""

from __future__ import annotations

import sys
from typing import Any

PROP_REFDES = "Поз. обозначение"
PROP_MATERIAL_QTY = "Количество материала"
PROP_PRODUCT_CODE = "Код продукции"

PROG_ID = "KOMPAS.Application.7"


class KompasComApi:
    """Живой КОМПАС через win32com. Создаётся в Windows VM при запущенном КОМПАС."""

    def __init__(self) -> None:
        try:
            import pythoncom
            import win32com.client
        except ImportError as exc:  # pragma: no cover - на Mac не выполняется
            raise SystemExit(
                "КОМПАС доступен только в Windows: pip install pywin32 (Windows VM)"
            ) from exc
        pythoncom.CoInitialize()
        self._win32com = win32com.client
        self.app = win32com.client.Dispatch(PROG_ID)

    # --- документ -----------------------------------------------------------------------
    def top_part(self) -> tuple[Any, str]:
        doc = self.app.ActiveDocument
        file_name = str(doc.FileName or "") if doc is not None else ""
        if doc is None or not file_name.lower().endswith(".a3d"):
            raise SystemExit("Откройте сборку (.a3d) в КОМПАС-3D")
        return doc.TopPart, file_name

    def version(self) -> str:
        return f"KOMPAS-3D {self.app.Version}"

    # --- интерфейс KompasApi -------------------------------------------------------------
    def name(self, part: Any) -> str:
        return str(part.Name or "")

    def children(self, part: Any) -> list[Any]:
        parts = part.Parts
        return [parts.Part(i) for i in range(parts.Count)]

    def is_assembly(self, part: Any) -> bool:
        return not part.Detail

    def is_excluded(self, part: Any) -> bool:
        return bool(getattr(part, "Excluded", False))

    def marking(self, part: Any) -> str:
        return str(part.Marking or "").strip()

    def product_code(self, part: Any) -> str:
        return str(self._property(part, PROP_PRODUCT_CODE) or "").strip()

    def refdes(self, part: Any) -> str | None:
        value = self._property(part, PROP_REFDES)
        return str(value).strip() if value not in (None, "") else None

    def material_qty(self, part: Any) -> float | None:
        value = self._property(part, PROP_MATERIAL_QTY)
        if value in (None, ""):
            return None
        return float(str(value).replace(",", "."))

    def _property(self, part: Any, name: str) -> Any:
        # TODO(API7): чтение пользовательского свойства через IPropertyMng / IPropertyKeeper —
        # сверить с SDK в VM
        raise NotImplementedError("Чтение пользовательских свойств сверяется с SDK КОМПАС в VM")


def is_windows() -> bool:
    return sys.platform == "win32"
