"""命令输入框的命令解析与分发。

界面顶部的命令输入框只负责收集文本，具体命令通过 CommandRegistry 注册，
新增命令无需改动输入框或界面文件，保持模块化。
"""

from __future__ import annotations

import shlex
from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class CommandResult:
    ok: bool
    message: str = ""

    @classmethod
    def success(cls, message: str = "") -> "CommandResult":
        return cls(True, message)

    @classmethod
    def failure(cls, message: str) -> "CommandResult":
        return cls(False, message)


# handler(参数列表) -> CommandResult（命令处理函数通常绑定在主窗口上）
Handler = Callable[[list[str]], CommandResult]


@dataclass(frozen=True)
class CommandSpec:
    name: str
    usage: str
    description: str
    aliases: tuple[str, ...]
    handler: Handler


class CommandRegistry:
    def __init__(self) -> None:
        self._specs: dict[str, CommandSpec] = {}

    def register(
        self,
        name: str,
        handler: Handler,
        *,
        usage: str = "",
        description: str = "",
        aliases: tuple[str, ...] = (),
    ) -> None:
        spec = CommandSpec(
            name=name,
            usage=usage or name,
            description=description,
            aliases=aliases,
            handler=handler,
        )
        for key in (name, *aliases):
            normalized = key.lower()
            if normalized in self._specs:
                raise ValueError(f"命令已注册：{normalized}")
            self._specs[normalized] = spec

    def execute(self, raw: str) -> CommandResult:
        text = raw.strip()
        if not text:
            return CommandResult.failure("请输入命令，输入 help 查看可用命令")

        try:
            parts = shlex.split(text)
        except ValueError as exc:
            return CommandResult.failure(f"命令格式有误：{exc}")

        name, args = parts[0].lower(), parts[1:]
        spec = self._specs.get(name)
        if spec is None:
            return CommandResult.failure(f"未知命令：{parts[0]}。输入 help 查看可用命令")

        try:
            result = spec.handler(args)
        except Exception as exc:  # 命令失败不应让界面崩溃
            return CommandResult.failure(f"命令执行失败：{exc}")
        return result if result is not None else CommandResult.success()

    def specs(self) -> list[CommandSpec]:
        """按注册顺序返回命令（同一命令的别名只出现一次）。"""
        seen: set[str] = set()
        unique: list[CommandSpec] = []
        for spec in self._specs.values():
            if spec.name in seen:
                continue
            seen.add(spec.name)
            unique.append(spec)
        return unique

    def help_text(self) -> str:
        rows = [f"{spec.usage:<24}{spec.description}" for spec in self.specs()]
        return "\n".join(rows)
