"""转换器包。

与界面层（app/、windows/、ui/）完全独立：
- registry 提供界面所需的描述信息；
- base 定义实现契约；
- impl/ 放置各个具体转换器实现（当前已有 deb2arch）。
"""

from converters.base import PackageConverter
from converters.registry import (
    ConverterInfo,
    get_converter,
    list_available_converters,
    list_converters,
    register,
)

__all__ = [
    "PackageConverter",
    "ConverterInfo",
    "get_converter",
    "list_available_converters",
    "list_converters",
    "register",
]
