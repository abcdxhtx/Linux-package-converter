"""转换器可声明的设置项（插件式设置）。

转换器在这里声明「我有哪些设置、放在哪个分类、用什么控件呈现」，
设置页只负责按声明渲染，不认识任何具体转换器。

用法（在转换器实现模块里）::

    class DebToArchConverter(PackageConverter):
        info = ConverterInfo(...)

        def settings(self) -> list[SettingSpec]:
            return [
                SettingSpec.int_range(
                    key="compression_level",
                    title="压缩等级",
                    default=3,
                    minimum=1,
                    maximum=19,
                    category="压缩等级",
                    description="数值越高压缩率越好，但速度越慢。",
                )
            ]
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Literal

# Qt 支持的设置页控件类型：滑块 / 数字框 / 下拉框 / 复选框 / 单行文本 / 按钮
WidgetKind = Literal["slider", "spinbox", "combobox", "checkbox", "lineedit", "button"]


@dataclass(frozen=True)
class SettingOption:
    """下拉框的一个选项。"""

    value: Any
    label: str


@dataclass(frozen=True)
class SettingSpec:
    """一个设置项的全部声明信息。"""

    key: str
    title: str
    default: Any
    widget: WidgetKind = "lineedit"
    category: str = "通用"
    description: str = ""
    # 数值型
    minimum: int = 0
    maximum: int = 100
    step: int = 1
    suffix: str = ""
    # 下拉框
    options: tuple[SettingOption, ...] = field(default_factory=tuple)
    # 按钮型控件：由软件执行声明的动作（例如打开文件）
    action: str = ""
    target: str = ""

    # ---------------------------------------------------------------- 工厂方法
    @classmethod
    def int_range(
        cls,
        key: str,
        title: str,
        default: int,
        minimum: int,
        maximum: int,
        *,
        category: str = "通用",
        description: str = "",
        suffix: str = "",
        widget: WidgetKind = "slider",
    ) -> "SettingSpec":
        return cls(
            key=key,
            title=title,
            default=default,
            widget=widget,
            category=category,
            description=description,
            minimum=minimum,
            maximum=maximum,
            suffix=suffix,
        )

    @classmethod
    def choice(
        cls,
        key: str,
        title: str,
        default: Any,
        options: list[tuple[Any, str]],
        *,
        category: str = "通用",
        description: str = "",
    ) -> "SettingSpec":
        return cls(
            key=key,
            title=title,
            default=default,
            widget="combobox",
            category=category,
            description=description,
            options=tuple(SettingOption(value, label) for value, label in options),
        )

    @classmethod
    def boolean(
        cls,
        key: str,
        title: str,
        default: bool,
        *,
        category: str = "通用",
        description: str = "",
    ) -> "SettingSpec":
        return cls(
            key=key,
            title=title,
            default=default,
            widget="checkbox",
            category=category,
            description=description,
        )

    @classmethod
    def text(
        cls,
        key: str,
        title: str,
        default: str = "",
        *,
        category: str = "通用",
        description: str = "",
    ) -> "SettingSpec":
        return cls(
            key=key,
            title=title,
            default=default,
            widget="lineedit",
            category=category,
            description=description,
        )

    @classmethod
    def button(
        cls,
        key: str,
        title: str,
        action: str,
        target: str = "",
        *,
        category: str = "通用",
        description: str = "",
    ) -> "SettingSpec":
        return cls(
            key=key,
            title=title,
            default="",
            widget="button",
            category=category,
            description=description,
            action=action,
            target=target,
        )

    # -------------------------------------------------------------------- 工具
    def coerce(self, value: Any) -> Any:
        """把界面上的值转换成该设置项应有的类型，并做范围约束。"""
        try:
            if self.widget in ("slider", "spinbox"):
                number = int(value)
                return max(self.minimum, min(self.maximum, number))
            if self.widget == "checkbox":
                return bool(value)
            if self.widget == "combobox":
                allowed = [option.value for option in self.options]
                return value if value in allowed else self.default
            if self.widget == "button":
                return ""
            return "" if value is None else str(value)
        except (TypeError, ValueError):
            return self.default


# 设置项分组：一个分类里可以有多个转换器的设置
@dataclass
class SettingGroup:
    """同一分类下、来自某个转换器的一组设置。"""

    converter_id: str
    converter_name: str
    specs: list[SettingSpec]


def collect_specs(getter: Callable[[], list[SettingSpec]] | None) -> list[SettingSpec]:
    """安全地取出一个转换器的设置声明；出错时返回空列表，不影响其它转换器。"""
    if getter is None:
        return []
    try:
        specs = getter() or []
    except Exception:
        return []
    return [spec for spec in specs if isinstance(spec, SettingSpec)]
