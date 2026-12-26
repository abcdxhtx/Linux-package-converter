"""DEB → Arch Linux 转换器（独立目录）。

目录结构：
- ``converter.py``：转换库代码；
- ``converter.json``：配置文件（元信息 / 格式声明）；
- ``data/``：该插件自己的数据（设置等，运行时生成）。
"""

from __future__ import annotations

from .converter import (
    CONVERTER,
    DebToArchConverter,
    handle_control_event,
    main,
    mapping_info,
    provide_declaration,
    provide_page_controls,
    provide_settings,
)

__all__ = [
    "CONVERTER",
    "DebToArchConverter",
    "handle_control_event",
    "main",
    "mapping_info",
    "provide_declaration",
    "provide_page_controls",
    "provide_settings",
]
