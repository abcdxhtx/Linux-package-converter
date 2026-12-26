"""转换器（插件）设置的持久化。

每个转换器的设置写在它自己的目录里：``<转换器目录>/data/settings.json``。
与主程序无关的转换器只通过本模块读写，不直接碰文件路径。
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Any

from converters.registry import ConverterInfo
from converters.settings_spec import SettingSpec


def plugin_data_dir(converter_id: str) -> Path:
    """返回某转换器自己的数据目录，按需创建。

    包式转换器（目录 + ``__init__.py``）用其目录下的 ``data/``；
    单文件转换器退化为同目录的 ``<模块名>.data/``。
    """
    base: Path | None = None
    try:
        from converters.registry import get_converter

        info = get_converter(converter_id)
        if info is not None:
            spec = importlib.util.find_spec(info.module)
            if spec is not None and spec.origin:
                origin = Path(spec.origin)
                if origin.name == "__init__.py":
                    base = origin.parent / "data"
                else:
                    base = origin.parent / f"{origin.stem}.data"
    except Exception:
        base = None
    if base is None:
        base = Path(__file__).resolve().parent / "impl" / f"{converter_id}.data"
    base.mkdir(parents=True, exist_ok=True)
    return base


class ConverterSettings:
    """按转换器 id 分散存放的 JSON 设置。"""

    def __init__(self, root: str | Path | None = None) -> None:
        self._root = Path(root) if root is not None else None

    # ------------------------------------------------------------------ 路径
    def _file(self, converter_id: str) -> Path:
        base = self._root / converter_id if self._root is not None else plugin_data_dir(converter_id)
        base.mkdir(parents=True, exist_ok=True)
        return base / "settings.json"

    def _load(self, converter_id: str) -> dict[str, Any]:
        path = self._file(converter_id)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _save(self, converter_id: str, data: dict[str, Any]) -> None:
        path = self._file(converter_id)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(
            json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True),
            encoding="utf-8",
        )
        tmp.replace(path)

    # -------------------------------------------------------------------- 读
    def get(self, converter_id: str, spec: SettingSpec) -> Any:
        data = self._load(converter_id)
        if spec.key not in data:
            return spec.default
        return spec.coerce(data[spec.key])

    def get_value(self, converter_id: str, key: str, default: Any = None) -> Any:
        data = self._load(converter_id)
        return data.get(key, default)

    def get_int(self, converter_id: str, key: str, default: int) -> int:
        try:
            return int(self._load(converter_id).get(key, default))
        except (TypeError, ValueError):
            return default

    # -------------------------------------------------------------------- 写
    def set(self, converter_id: str, key: str, value: Any) -> None:
        data = self._load(converter_id)
        data[key] = value
        self._save(converter_id, data)

    def reset(self, converter_id: str, spec: SettingSpec) -> None:
        data = self._load(converter_id)
        data.pop(spec.key, None)
        self._save(converter_id, data)

    def reset_converter(self, converter_id: str, specs: list[SettingSpec]) -> None:
        data = self._load(converter_id)
        for spec in specs:
            data.pop(spec.key, None)
        self._save(converter_id, data)

    def is_customized(self, converter_id: str, spec: SettingSpec) -> bool:
        return spec.key in self._load(converter_id)


# 模块级单例，转换器实现里可以直接用
_default_store: ConverterSettings | None = None


def get_store() -> ConverterSettings:
    global _default_store
    if _default_store is None:
        _default_store = ConverterSettings()
    return _default_store


def read_setting(converter_id: str, spec: SettingSpec) -> Any:
    return get_store().get(converter_id, spec)


def read_int(converter_id: str, key: str, default: int) -> int:
    return get_store().get_int(converter_id, key, default)


def available_groups(
    declared: dict[str, list[SettingSpec]] | None = None,
) -> list[tuple[str, list[tuple[ConverterInfo, list[SettingSpec]]]]]:
    """按分类汇总所有转换器声明的设置，供设置页渲染。

    返回 [(分类名, [(转换器信息, 设置项列表), ...]), ...]；
    分类顺序按首次出现的顺序排列，同一个转换器在同一分类下只出现一次。
    ``declared`` 用于传入最近一次控件声明，避免重复询问转换器。
    """
    from converters.registry import list_converters, resolve_settings_provider
    from converters.settings_spec import collect_specs

    order: list[str] = []
    buckets: dict[str, list[tuple[ConverterInfo, list[SettingSpec]]]] = {}
    registered_ids = {raw.id for raw in list_converters()}

    for raw_info in list_converters():
        info = resolve_settings_provider(raw_info)
        if declared is not None and raw_info.id in declared:
            specs = list(declared[raw_info.id])
        else:
            specs = collect_specs(getattr(info, "settings_provider", None))
        if not specs:
            continue
        per_category: dict[str, list[SettingSpec]] = {}
        for spec in specs:
            per_category.setdefault(spec.category or "通用", []).append(spec)
        for category, items in per_category.items():
            if category not in buckets:
                buckets[category] = []
                order.append(category)
            buckets[category].append((info, items))

    if declared is not None:
        from types import SimpleNamespace

        for converter_id, specs in declared.items():
            if converter_id in registered_ids or not specs:
                continue
            info = SimpleNamespace(
                id=converter_id,
                name=converter_id,
                source="",
                target="",
                description="",
                module="",
                implemented=False,
                config={},
                settings_provider=None,
            )
            per_category = {}
            for spec in specs:
                per_category.setdefault(spec.category or "通用", []).append(spec)
            for category, items in per_category.items():
                if category not in buckets:
                    buckets[category] = []
                    order.append(category)
                buckets[category].append((info, items))

    return [(category, buckets[category]) for category in order]
