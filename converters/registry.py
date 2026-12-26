"""转换器注册表：UI 只认识这里的描述信息，不依赖任何具体实现。"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from importlib.util import find_spec
from pathlib import Path
from typing import Any, Callable


@dataclass(frozen=True)
class ConverterInfo:
    """一个转换器对界面的全部可见信息。"""

    id: str
    name: str
    source: str
    target: str
    description: str
    module: str
    implemented: bool = False
    # 可接受的源文件格式（扩展名，不带点）；为空时退回 [source]
    source_formats: tuple[str, ...] = field(default_factory=tuple)
    # 从转换器配置文件（converter.json）读到的原始元信息
    config: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)
    # 转换器可选地提供一个函数，返回它支持的设置项列表；
    # 设置页据此自动生成界面，不需要认识具体转换器。
    settings_provider: Callable[[], list[Any]] | None = field(default=None, repr=False, compare=False)


_CONVERTERS: list[ConverterInfo] = [
    ConverterInfo(
        id="deb2arch",
        name="deb 转 Arch Linux",
        source="deb",
        target="pkg.tar.zst",
        description="将 Debian / Ubuntu 的 .deb 软件包转换为 Arch Linux 的 .pkg.tar.zst 包。",
        module="converters.impl.deb2arch",
        implemented=True,
        # 设置项由实现模块提供（模块级 provide_settings 函数），
        # 这里延迟解析，避免注册表反向依赖实现细节。
        settings_provider=None,
    ),
    ConverterInfo(
        id="deb2rpm",
        name="DEB 转 RPM",
        source="deb",
        target="rpm",
        description="将 Debian / Ubuntu 的 .deb 软件包重新打包为 RPM 软件包。",
        module="converters.impl.deb2rpm",
    ),
    ConverterInfo(
        id="rpm2deb",
        name="RPM 转 DEB",
        source="rpm",
        target="deb",
        description="将 Fedora / openSUSE 的 .rpm 软件包转换为 Debian 软件包。",
        module="converters.impl.rpm2deb",
    ),
    ConverterInfo(
        id="targz2zip",
        name="TAR.GZ 转 ZIP",
        source="tar.gz",
        target="zip",
        description="解包 tar.gz 归档并重新打包为通用的 zip 压缩包。",
        module="converters.impl.targz2zip",
    ),
    ConverterInfo(
        id="zip2targz",
        name="ZIP 转 TAR.GZ",
        source="zip",
        target="tar.gz",
        description="解包 zip 归档并重新打包为 tar.gz 压缩包。",
        module="converters.impl.zip2targz",
    ),
    ConverterInfo(
        id="appimage2deb",
        name="AppImage 转 DEB",
        source="AppImage",
        target="deb",
        description="提取 AppImage 内容并封装为可安装的 Debian 软件包。",
        module="converters.impl.appimage2deb",
    ),
]


# ---------------------------------------------------------------- 配置文件
def _converter_config_path(module: str) -> Path | None:
    """定位转换器配置文件：包内 converter.json，或模块旁的 <name>.converter.json。"""
    try:
        spec = find_spec(module)
    except (ImportError, ModuleNotFoundError, ValueError):
        return None
    if spec is None or not spec.origin:
        return None
    origin = Path(spec.origin)
    if origin.name == "__init__.py":
        return origin.parent / "converter.json"
    return origin.with_suffix(".converter.json")


def _load_converter_config(module: str) -> dict[str, Any]:
    path = _converter_config_path(module)
    if path is None or not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _apply_config(info: ConverterInfo) -> ConverterInfo:
    """用配置文件里的元信息覆盖注册表默认值（保持向后兼容）。"""
    try:
        config = _load_converter_config(info.module)
        if not config:
            return info
        source_formats = tuple(str(x) for x in (config.get("source_formats") or []))
        target_formats = config.get("target_formats") or []
        return replace(
            info,
            name=str(config.get("name") or info.name),
            description=str(config.get("description") or info.description),
            source=source_formats[0] if source_formats else info.source,
            target=(str(target_formats[0]) if target_formats else info.target),
            source_formats=source_formats or info.source_formats,
            config=config,
        )
    except Exception:
        return info


_CONVERTERS = [_apply_config(info) for info in _CONVERTERS]


def resolve_settings_provider(info: ConverterInfo) -> ConverterInfo:
    """按需从实现模块取出 settings_provider，并返回带该字段的新 info。"""
    if info.settings_provider is not None or not info.implemented:
        return info
    try:
        import importlib

        module = importlib.import_module(info.module)
    except Exception:
        return info
    provider = getattr(module, "provide_settings", None)
    if provider is None:
        return info
    return replace(info, settings_provider=provider)


def list_converters() -> list[ConverterInfo]:
    """按注册顺序返回全部转换器（含尚未实现的占位项）。"""
    return list(_CONVERTERS)


def list_available_converters() -> list[ConverterInfo]:
    """只返回已经接入引擎、真正可用的转换器。

    界面引导菜单使用这个列表：有 1 个就显示 1 个，有 5 个就显示 5 个。
    """
    return [info for info in _CONVERTERS if info.implemented]


def get_converter(converter_id: str) -> ConverterInfo | None:
    for info in _CONVERTERS:
        if info.id == converter_id:
            return info
    return None


def register(info: ConverterInfo) -> None:
    """供扩展模块在启动时注册新的转换器。"""
    if get_converter(info.id) is not None:
        raise ValueError(f"转换器 id 已存在：{info.id}")
    _CONVERTERS.append(_apply_config(info))
