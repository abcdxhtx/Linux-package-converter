"""转换前的「信息预览」数据结构。

界面用它展示软件包详情，转换器负责填充；
两边只通过这个数据类通信，界面不需要知道 .deb / .rpm 的内部结构。
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class DependencyEntry:
    """一条依赖及其映射结果。"""

    source: str          # 源格式里的名字，例如 libc6
    target: str          # 目标格式里的名字，例如 glibc
    mapped: bool         # 是否命中了内置映射表
    constraint: str = ""  # 源格式里的版本约束，例如 (>= 2.34)
    note: str = ""       # 额外说明（被忽略的约束等）

    @property
    def status(self) -> str:
        if not self.mapped:
            return "未映射"
        return "已映射" if self.target != self.source else "同名"


@dataclass
class PackageInspection:
    """源包解析结果，供界面展示。"""

    source_path: str = ""
    name: str = ""
    version: str = ""
    target_version: str = ""
    arch: str = ""
    target_arch: str = ""
    description: str = ""
    author: str = ""
    author_email: str = ""
    homepage: str = ""
    license: str = ""
    installed_size: int = 0
    dependencies: list[DependencyEntry] = field(default_factory=list)
    optional_dependencies: list[DependencyEntry] = field(default_factory=list)
    provides: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    replaces: list[str] = field(default_factory=list)
    backup: list[str] = field(default_factory=list)
    skipped_scripts: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def unmapped_count(self) -> int:
        return sum(1 for dep in self.dependencies if not dep.mapped)
