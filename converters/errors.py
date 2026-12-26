"""转换引擎的异常类型。"""

from __future__ import annotations


class ConversionError(Exception):
    """转换过程中可预期的失败（输入不合法、格式不支持等）。"""


class InvalidDebPackage(ConversionError):
    """不是有效的 Debian 软件包。"""


class UnsafeArchiveMember(ConversionError):
    """归档中包含不安全的路径（绝对路径 / .. / 逃逸符号链接）。"""
