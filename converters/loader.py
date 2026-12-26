"""按注册表加载转换器实现。"""

from __future__ import annotations

import importlib
import inspect

from converters.base import PackageConverter
from converters.registry import ConverterInfo, get_converter


def load_converter(converter_id: str) -> PackageConverter:
    info = get_converter(converter_id)
    if info is None:
        raise KeyError(f"未知转换器：{converter_id}")
    if not info.implemented:
        raise NotImplementedError(f"{info.name} 的转换引擎尚未接入")

    module = importlib.import_module(info.module)
    instance = getattr(module, "CONVERTER", None)
    if isinstance(instance, PackageConverter):
        return instance

    for _, candidate in inspect.getmembers(module, inspect.isclass):
        if (
            issubclass(candidate, PackageConverter)
            and candidate is not PackageConverter
            and getattr(candidate, "info", None) is not None
        ):
            return candidate()
    raise ImportError(f"{info.module} 中没有找到 PackageConverter 实现")
