"""转换器与软件本体之间的控件协议。

- 设置页控件由 Qt 提供，转换器声明类型和参数后由设置页渲染；
- 转换页控件由软件本体预制，转换器只决定哪些显示并提交参数；
- 控件响应交回转换器处理，转换器可以删除控件，或添加/修改控件。

这里只描述协议和状态，不依赖任何具体窗口，也不绑定具体转换器。
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any, Mapping

from converters.settings_spec import SettingSpec


SETTING_WIDGET_KINDS = ("slider", "spinbox", "combobox", "checkbox", "lineedit", "button")

PAGE_CONTROL_ID = str


@dataclass(frozen=True)
class ControlEvent:
    """用户操作控件后，软件交给转换器的事件。"""

    id: str
    event: str
    value: Any = None
    params: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class PageControlSpec:
    """转换页预制控件。id 是重新发布时定位控件的唯一标识。"""

    id: PAGE_CONTROL_ID
    title: str
    description: str = ""
    visible: bool = True
    params: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ConverterDeclaration:
    """转换器加载时一次提交的两组控件声明。"""

    setting_controls: tuple[SettingSpec, ...] = ()
    page_controls: tuple[PageControlSpec, ...] = ()
    converter_id: str = ""


@dataclass(frozen=True)
class ControlRepublish:
    """重新发布操作：删除指定控件，或添加/修改指定控件。"""

    op: str
    id: str
    params: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def delete(cls, control_id: str) -> "ControlRepublish":
        return cls("delete", control_id)

    @classmethod
    def upsert(cls, control_id: str, params: Mapping[str, Any] | None = None) -> "ControlRepublish":
        return cls("upsert", control_id, dict(params or {}))


@dataclass
class PageControlState:
    """软件当前实际渲染的转换页控件。"""

    specs: dict[str, PageControlSpec] = field(default_factory=dict)

    def visible(self, control_id: str) -> bool:
        spec = self.specs.get(control_id)
        return bool(spec and spec.visible)

    def params(self, control_id: str) -> dict[str, Any]:
        spec = self.specs.get(control_id)
        return dict(spec.params) if spec is not None else {}

    def ids(self, visible_only: bool = False) -> list[str]:
        return [
            control_id
            for control_id, spec in self.specs.items()
            if not visible_only or spec.visible
        ]

    def apply_declaration(self, controls: tuple[PageControlSpec, ...]) -> None:
        self.specs = {spec.id: spec for spec in controls if spec.id}

    def apply(self, republish: ControlRepublish) -> None:
        if republish.op == "delete":
            self.specs.pop(republish.id, None)
            return
        if republish.op != "upsert" or not republish.id:
            return
        current = self.specs.get(republish.id)
        if current is None:
            current = PageControlSpec(
                id=republish.id,
                title=republish.id,
                visible=True,
            )
        merged = dict(current.params)
        merged.update(republish.params)
        if "visible" in merged:
            visible = bool(merged.pop("visible"))
        else:
            visible = current.visible
        if "title" in merged:
            title = str(merged.pop("title"))
        else:
            title = current.title
        if "description" in merged:
            description = str(merged.pop("description"))
        else:
            description = current.description
        self.specs[current.id] = replace(
            current,
            title=title,
            description=description,
            visible=visible,
            params=merged,
        )


@dataclass
class ControlSession:
    """一次转换器加载期间的声明、渲染和重新发布状态。"""

    declaration: ConverterDeclaration | None = None
    page_controls: PageControlState = field(default_factory=PageControlState)
    republished: list[ControlRepublish] = field(default_factory=list)

    @property
    def setting_controls(self) -> tuple[SettingSpec, ...]:
        if self.declaration is None:
            return ()
        return self.declaration.setting_controls

    def load(self, declaration: ConverterDeclaration) -> None:
        self.declaration = declaration
        self.page_controls.apply_declaration(declaration.page_controls)
        self.republished.clear()

    def republish(self, *operations: ControlRepublish) -> None:
        self.republish_operations(*operations)

    def republish_operations(self, *operations: ControlRepublish) -> None:
        for operation in operations:
            self.page_controls.apply(operation)
            self.republished.append(operation)

    def emit(self, event: ControlEvent) -> ControlEvent:
        """事件本身由转换器回调处理；这里保留事件以便上层传递。"""
        return event
