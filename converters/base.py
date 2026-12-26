"""转换器的统一接口。

界面只依赖 ConverterInfo；真正的转换逻辑由各实现模块完成，
从而实现 UI 与转换引擎的彻底解耦。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import TYPE_CHECKING, Callable

from converters.registry import ConverterInfo

if TYPE_CHECKING:
    from converters.controls import ControlEvent, ControlRepublish, ConverterDeclaration

ProgressCallback = Callable[[int, str], None]

# 「文件夹」是软件强制提供的输出格式：任何转换器都会自动多出这一项，
# 不需要转换器自己声明；未选择任何输入文件时默认就用它。
FOLDER_FORMAT = "folder"
FOLDER_FORMAT_LABEL = "文件夹"


class PackageConverter(ABC):
    """所有转换器实现的基类。

    与主程序的约定全部通过函数调用完成：
    - ``source_formats()``：声明可接受的源文件格式（扩展名，不带点）；
    - ``settings()`` / ``provide_settings()``：声明需要哪些设置控件；
    - ``output_formats(source)``：声明可输出的格式。source 为 None 时表示
      「尚未选择输入」，用于在打开转换器时先给出一个候选列表；选择输入后
      再调用一次，可按实际文件返回更精确的结果。
    - ``convert(...)``：执行转换。

    「文件夹」这一输出格式由软件强制加入，转换器无需声明或实现。
    """

    info: ConverterInfo

    def source_formats(self) -> list[str]:
        """本转换器可接受的源文件扩展名（不带点）。默认取自 info。"""
        formats = list(getattr(self.info, "source_formats", ()) or ())
        return formats or [self.info.source]

    def output_formats(self, source: Path | None = None) -> list[str]:
        """可输出的格式（不含「文件夹」，软件会自动追加）。

        source 为 None 表示尚未选择输入；否则为已选择的源文件路径，
        转换器可读取该文件返回更精确的结果。默认返回 info.target。
        """
        return [self.info.target]

    def declaration(self) -> "ConverterDeclaration | None":
        """返回设置页控件与转换页预置控件的完整声明；无声明时返回 None。"""
        return None

    def handle_control_event(
        self, event: "ControlEvent"
    ) -> tuple["ControlRepublish", ...]:
        """接收控件响应，返回要重新发布的控件操作。"""
        return ()

    @abstractmethod
    def convert(
        self,
        source: Path,
        destination: Path,
        progress: ProgressCallback | None = None,
        workdir: Path | None = None,
        options: dict | None = None,
    ) -> Path:
        """执行转换并返回输出文件路径。

        destination 为实现约定的输出目录；workdir 为可选的临时工作目录，
        不传时由实现自行决定（应优先选与输出同盘的位置，避免撑爆 /tmp）。
        options 为本次转换的临时参数（覆盖已保存的设置，不写回配置）。
        """

    def validate(self, source: Path) -> None:
        """可选的输入校验，默认只检查文件是否存在。"""
        if not source.is_file():
            raise FileNotFoundError(source)


def output_format_choices(
    converter: PackageConverter, source: Path | None = None
) -> list[tuple[str, str]]:
    """返回输出格式选项 [(值, 显示文本)]，保证「文件夹」始终在首位。

    软件强制提供「文件夹」，与转换器是否声明无关；随后是转换器声明的格式。
    """
    choices: list[tuple[str, str]] = [(FOLDER_FORMAT, FOLDER_FORMAT_LABEL)]
    seen = {FOLDER_FORMAT}
    try:
        formats = converter.output_formats(source)
    except Exception:
        formats = []
    for fmt in formats:
        if not fmt or fmt in seen:
            continue
        seen.add(fmt)
        choices.append((fmt, fmt))
    return choices
