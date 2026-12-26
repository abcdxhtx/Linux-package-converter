"""DEB → Arch Linux（.pkg.tar.zst）转换器。

只做“格式转换”：读取 .deb 的 control 与 data，按 Arch 包结构重新打包。
依赖映射是尽力而为，未识别的依赖会保留原名并在日志中提示。
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import tempfile
import time
from pathlib import Path
from typing import Callable

from converters.arch_package import (
    DEFAULT_ZSTD_LEVEL,
    ArchPackageMetadata,
    build_arch_folder,
    build_arch_package,
)
from converters.base import FOLDER_FORMAT, PackageConverter
from converters.controls import (
    ControlEvent,
    ControlRepublish,
    ConverterDeclaration,
    PageControlSpec,
)
from converters.deb_archive import TOP_LEVEL_REMAP, DebArchive, DebianControl
from converters.desktop_compat import enable_electron_wayland_ime
from converters.deps import (
    BUILTIN_MAP_PATH,
    first_dependency_name,
    load_dependency_map,
    parse_conflict_field,
    parse_dependency_field,
    parse_optional_field,
    parse_provides_field,
)
from converters.errors import ConversionError, InvalidDebPackage
from converters.inspect import DependencyEntry, PackageInspection
from converters.settings_spec import SettingSpec
from converters.registry import ConverterInfo

ProgressCallback = Callable[[int, str], None]

ARCH_MAP = {
    "all": "any",
    "any": "any",
    "amd64": "x86_64",
    "i386": "i686",
    "i486": "i686",
    "i586": "i686",
    "arm64": "aarch64",
    "armhf": "armv7h",
    "armel": "armv6h",
    "ppc64el": "ppc64le",
    "ppc64": "ppc64",
    "s390x": "s390x",
    "riscv64": "riscv64",
    "mips64el": "mips64el",
}

HELPER_SCRIPTS = ("preinst", "postinst", "prerm", "postrm")


def _report(progress: ProgressCallback | None, percent: int, message: str) -> None:
    if progress is not None:
        progress(percent, message)


def _available_bytes(path: Path) -> int:
    """返回 path 所在文件系统的可用字节数（path 不存在时向上找已存在的父目录）。"""
    probe = path
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    try:
        return shutil.disk_usage(probe).free
    except OSError:
        return 0


def _human(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"


class _ProgressThrottle:
    """把高频的细分进度压成「百分比变化时才上报」，避免刷屏。"""

    def __init__(self, progress: ProgressCallback | None, base: int, span: int) -> None:
        self._progress = progress
        self._base = base
        self._span = span
        self._last_percent = -1
        self._last_message = ""

    def update(self, done: int, total: int, template: str) -> None:
        if self._progress is None:
            return
        ratio = done / total if total else 1.0
        ratio = max(0.0, min(1.0, ratio))
        percent = self._base + int(ratio * self._span)
        if percent == self._last_percent:
            return
        self._last_percent = percent
        message = template.format(done=_human(done), total=_human(total))
        self._last_message = message
        self._progress(percent, message)


def _check_space(target: Path, needed: int, label: str) -> None:
    """解包前先确认目标盘放得下，避免解到一半才报 No space left。"""
    free = _available_bytes(target)
    if free and needed > free:
        raise ConversionError(
            f"{label}空间不足：需要约 {_human(needed)}，"
            f"但 {target} 所在磁盘只剩 {_human(free)}。"
            "请清理该磁盘，或用 workdir 参数指定空间更大的临时目录。"
        )


def _arch_name(name: str) -> str:
    name = name.strip().lower()
    name = re.sub(r"[^a-z0-9@._+-]", "-", name)
    name = name.strip("-")
    if not name:
        raise InvalidDebPackage("control 中的 Package 字段为空")
    return name


def _arch_arch(value: str) -> str:
    value = value.strip().lower()
    return ARCH_MAP.get(value, value or "any")


def _sanitize_version_part(value: str) -> str:
    # Arch pkgver 不允许空白、/、:、-
    return re.sub(r"[^A-Za-z0-9._+~]", "_", value)


def map_version(debian_version: str) -> str:
    """把 Debian 版本映射成 Arch 的完整版本（epoch:pkgver-pkgrel）。"""
    version = debian_version.strip()
    if not version:
        raise InvalidDebPackage("control 中的 Version 字段为空")

    epoch = ""
    if ":" in version:
        epoch, version = version.split(":", 1)

    if "-" in version:
        upstream, debian_revision = version.rsplit("-", 1)
    else:
        upstream, debian_revision = version, ""

    pkgver = _sanitize_version_part(upstream)
    if debian_revision:
        if re.fullmatch(r"\d+(\.\d+)?", debian_revision):
            pkgrel = debian_revision
        else:
            # Debian 的 1ubuntu2 之类不是合法 pkgrel，塞回 pkgver 并固定 pkgrel=1
            pkgver += "_" + _sanitize_version_part(debian_revision)
            pkgrel = "1"
    else:
        pkgrel = "1"

    return f"{epoch}:{pkgver}-{pkgrel}" if epoch else f"{pkgver}-{pkgrel}"


def _map_backup_path(path: str) -> str:
    rel = path.strip().lstrip("/")
    return _map_relative(rel)


def _map_relative(rel: str) -> str:
    parts = rel.split("/", 1)
    if parts[0] in TOP_LEVEL_REMAP:
        mapped = TOP_LEVEL_REMAP[parts[0]]
        return mapped + (("/" + parts[1]) if len(parts) > 1 else "")
    return rel


def _find_license(staging: Path, package_name: str) -> str:
    candidates = list(staging.glob(f"usr/share/doc/{package_name}/copyright"))
    if not candidates:
        candidates = list(staging.glob("usr/share/doc/*/copyright"))
    for path in candidates:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")[:512_000]
        except OSError:
            continue
        match = re.search(r"(?im)^License:\s*(.+)$", text)
        if match:
            return match.group(1).strip()
    return ""


COMPRESSION_LEVEL_SPEC = SettingSpec.int_range(
    key="compression_level",
    title="压缩等级",
    default=DEFAULT_ZSTD_LEVEL,
    minimum=1,
    maximum=19,
    category="压缩等级",
    description=(
        "zstd 压缩等级：数值越大压缩率越高、速度越慢。"
        f"Arch 官方默认是 {DEFAULT_ZSTD_LEVEL}；留空则使用默认值。"
    ),
    suffix=" 级",
)


UNMAPPED_POLICY_SPEC = SettingSpec.choice(
    key="unmapped_deps",
    title="未映射依赖",
    default="keep",
    options=[
        ("skip", "跳过"),
        ("keep", "保留原名（默认，信息完整，可能装不上）"),
    ],
    category="依赖处理",
    description=(
        "Debian 依赖若没命中内置映射表，默认按原名写入；"
        "也可以选择跳过，避免 pacman 报「无法解决依赖」。"
    ),
)

DEPENDENCY_MAP_BUTTON_SPEC = SettingSpec.button(
    key="open_dependency_map",
    title="打开映射表文件",
    action="open_file",
    target=str(BUILTIN_MAP_PATH),
    category="依赖处理",
    description="打开内置的 Debian → Arch 依赖映射表，修改后重新转换即可生效。",
)

WAYLAND_IME_SPEC = SettingSpec.boolean(
    key="electron_wayland_ime",
    title="为 Electron 应用添加 Wayland 输入法参数",
    default=False,
    category="输入法",
    description=(
        "打开后，转换时会给 Electron 应用的桌面启动项追加 "
        "--ozone-platform=wayland 和 --enable-wayland-ime，"
        "用于解决 Wayland 下无法输入中文；关闭时保持原样。"
    ),
)


def provide_settings() -> list[SettingSpec]:
    """本转换器支持的设置项（设置页会自动渲染）。"""
    return [
        COMPRESSION_LEVEL_SPEC,
        UNMAPPED_POLICY_SPEC,
        DEPENDENCY_MAP_BUTTON_SPEC,
        WAYLAND_IME_SPEC,
    ]


def provide_page_controls() -> list[PageControlSpec]:
    """转换器选择在转换页显示的预制控件，并把参数一起交给软件。"""
    return [
        PageControlSpec(
            id="source_choice",
            title="源文件选择",
            description="选择 .deb 源文件或文件夹，并把选择变化交给转换器处理。",
            params={
                "path": "",
                "placeholder": "选择源文件或文件夹",
                "buttonText": "浏览…",
            },
        ),
        PageControlSpec(
            id="output_choice",
            title="输出格式与位置",
            description="显示转换器声明的输出格式，以及自动生成的输出位置。",
            params={
                "format": FOLDER_FORMAT,
                "path": "",
                "options": [],
                "autoName": True,
            },
        ),
        PageControlSpec(
            id="package_information",
            title="软件包信息",
            description="显示软件包解析结果。",
            params={
                "title": "软件包信息",
                "fields": [
                    "name", "version", "arch", "size",
                    "author", "email", "homepage", "license",
                ],
                "inspection": None,
            },
        ),
        PageControlSpec(
            id="dependency_mapping",
            title="依赖映射关系",
            description="显示源依赖到目标依赖的映射条目。",
            params={
                "title": "依赖库（Debian → Arch 映射）",
                "columns": ["源依赖（Debian）", "目标依赖（Arch）", "状态", "说明"],
                "dependencies": [],
            },
        ),
        PageControlSpec(
            id="conversion_progress",
            title="转换进度",
            description="显示转换进度和当前步骤说明。",
            params={"percent": 0, "message": "尚未开始", "state": "idle"},
        ),
        PageControlSpec(
            id="conversion_actions",
            title="日志与输出目录按钮",
            description="提供查看日志、打开输出目录和开始转换操作。",
            params={
                "log": "",
                "outputPath": "",
                "enabled": True,
                "startText": "开始转换",
            },
        ),
        PageControlSpec(
            id="compression_level",
            title="压缩等级",
            description="本次转换临时使用的压缩等级。",
            params={"value": 3, "minimum": 1, "maximum": 19, "suffix": " 级"},
        ),
    ]


def provide_declaration() -> ConverterDeclaration:
    """转换器加载时向软件提交的两组控件声明及参数。"""
    return ConverterDeclaration(
        converter_id="deb2arch",
        setting_controls=tuple(provide_settings()),
        page_controls=tuple(provide_page_controls()),
    )


def handle_control_event(event: ControlEvent) -> tuple[ControlRepublish, ...]:
    """转换器处理控件响应后，决定要重新发布哪些控件。"""
    if event.params.get("source") == "settings":
        if event.id == "compression_level":
            return (ControlRepublish.upsert("compression_level", {"value": event.value}),)
        return ()
    if event.id == "source_choice" and event.event == "path_changed":
        params = dict(event.params)
        params.update(
            {
                "path": event.value or "",
                "placeholder": "选择源文件或文件夹",
                "buttonText": "浏览…",
            }
        )
        return (ControlRepublish.upsert("source_choice", params),)
    if event.id == "output_choice" and event.event == "output_changed":
        params = dict(event.params)
        return (ControlRepublish.upsert(
            "output_choice",
            {
                "format": params.get("format", FOLDER_FORMAT),
                "path": params.get("path", ""),
                "options": params.get("options", []),
                "autoName": params.get("autoName", True),
            },
        ),)
    if event.id == "conversion_actions" and event.event == "clicked":
        if event.value == "start":
            return (ControlRepublish.upsert(
                "conversion_actions",
                {"startText": "正在转换…", "enabled": False},
            ),)
    if event.id == "conversion_progress" and event.event == "progress":
        params = dict(event.params)
        params["percent"] = event.value
        return (ControlRepublish.upsert("conversion_progress", params),)
    if event.id == "compression_level" and event.event == "value_changed":
        params = dict(event.params)
        params["value"] = event.value
        return (ControlRepublish.upsert("compression_level", params),)
    if event.id == "package_information" and event.event == "cleared":
        params = dict(event.params)
        params["inspection"] = None
        return (ControlRepublish.upsert("package_information", params),)
    return ()


def mapping_info() -> dict:
    """依赖映射表的统计信息，供界面展示。"""
    from converters.deps import mapping_stats

    return mapping_stats()


class DebToArchConverter(PackageConverter):
    info = ConverterInfo(
        id="deb2arch",
        name="DEB 转 Arch Linux",
        source="deb",
        target="pkg.tar.zst",
        description="将 Debian / Ubuntu 的 .deb 软件包转换为 Arch Linux 的 .pkg.tar.zst 包。",
        module="converters.impl.deb2arch",
        implemented=True,
        settings_provider=provide_settings,
    )

    def unmapped_policy(self) -> str:
        """未映射依赖的处理策略（skip / keep）。"""
        from converters.settings_store import read_setting

        value = read_setting(self.info.id, UNMAPPED_POLICY_SPEC)
        return str(value or "keep")

    def _resolve_level(self, overrides: dict) -> int:
        """临时覆盖优先，其次用户设置，最后默认值。"""
        if "compression_level" in overrides:
            try:
                return COMPRESSION_LEVEL_SPEC.coerce(overrides["compression_level"])
            except Exception:
                pass
        return self.compression_level()

    def compression_level(self) -> int:
        """从用户设置里读压缩等级；没设置过就用默认值。"""
        from converters.settings_store import read_setting

        value = read_setting(self.info.id, COMPRESSION_LEVEL_SPEC)
        return COMPRESSION_LEVEL_SPEC.coerce(value)

    def inspect(self, source: Path) -> PackageInspection:
        """解析 .deb 元数据与依赖映射，不执行打包。供界面预览用。"""
        source = Path(source).expanduser().resolve()
        self.validate(source)
        if source.suffix.lower() != ".deb":
            raise ConversionError(f"输入不是 .deb 文件：{source.name}")

        deb = DebArchive(source)
        with tempfile.TemporaryDirectory(prefix="deb2arch-inspect-") as tmp:
            workdir = Path(tmp)
            control = deb.read_control(workdir)
            fields = control.fields
            dep_map = load_dependency_map()

            name = _arch_name(fields.get("package", ""))
            version = fields.get("version", "")
            arch = _arch_arch(fields.get("architecture", "any"))
            target_version = map_version(version) if version else ""

            warnings: list[str] = []
            depends = _dependency_entries(
                _join_fields(fields, "pre-depends", "depends"), dep_map, warnings
            )
            optdepends = _dependency_entries(
                _join_fields(fields, "recommends", "suggests"), dep_map, warnings
            )

            maintainer = fields.get("maintainer", "")
            author, author_email = _split_maintainer(maintainer)

            try:
                installed_size = int(fields.get("installed-size", "0") or 0) * 1024
            except ValueError:
                installed_size = 0

            return PackageInspection(
                source_path=str(source),
                name=name,
                version=version,
                target_version=target_version,
                arch=fields.get("architecture", ""),
                target_arch=arch,
                description=(fields.get("description") or "").splitlines()[0].strip()
                if fields.get("description")
                else "",
                author=author,
                author_email=author_email,
                homepage=fields.get("homepage", ""),
                license="",
                installed_size=installed_size,
                dependencies=depends,
                optional_dependencies=optdepends,
                provides=parse_provides_field(fields.get("provides", ""), dep_map, warnings),
                conflicts=parse_conflict_field(
                    _join_fields(fields, "conflicts", "breaks"), dep_map, warnings
                ),
                replaces=parse_conflict_field(fields.get("replaces", ""), dep_map, warnings),
                backup=[_map_backup_path(p) for p in control.conffiles],
                skipped_scripts=list(control.scripts),
                warnings=warnings,
            )

    def output_formats(self, source: Path | None = None) -> list[str]:
        """可输出的格式（不含软件强制提供的「文件夹」）。"""
        return ["pkg.tar.zst"]

    def declaration(self) -> ConverterDeclaration:
        """加载时交给软件的控件声明（Qt 设置控件 + 预制转换页控件）。"""
        return provide_declaration()

    def handle_control_event(self, event: ControlEvent) -> tuple[ControlRepublish, ...]:
        """控件响应由转换器处理，返回需要重新发布的控件。"""
        return handle_control_event(event)

    def convert(
        self,
        source: Path,
        destination: Path,
        progress: ProgressCallback | None = None,
        workdir: Path | None = None,
        options: dict | None = None,
    ) -> Path:
        """执行转换。

        options 用于界面上的「本次临时设置」，会覆盖已保存的设置，但不写回配置。
        支持：compression_level、output_format（"pkg.tar.zst" 或 "folder"）。
        """
        source = Path(source).expanduser().resolve()
        destination = Path(destination).expanduser().resolve()
        self.validate(source)
        accepted = [fmt.lower().lstrip(".") for fmt in self.source_formats()]
        if source.suffix.lower().lstrip(".") not in accepted:
            raise ConversionError(
                f"输入不是本转换器支持的格式（{'/'.join(accepted)}）：{source.name}"
            )

        overrides = options or {}
        level = self._resolve_level(overrides)
        output_format = str(overrides.get("output_format") or "pkg.tar.zst").lower()

        _report(progress, 2, f"打开 {source.name}")
        deb = DebArchive(source)

        destination.mkdir(parents=True, exist_ok=True)

        # 临时工作目录：默认放在输出目录旁边（与最终产物同盘），
        # 而不是系统 /tmp —— 后者在不少发行版上是 tmpfs（内存盘），
        # 大包解压会直接把它撑爆，表现为 "No space left on device"。
        if workdir is not None:
            base_dir = Path(workdir).expanduser().resolve()
            base_dir.mkdir(parents=True, exist_ok=True)
            _report(progress, 4, f"工作目录：{base_dir}（指定）")
            ctx = tempfile.TemporaryDirectory(prefix="deb2arch-", dir=str(base_dir))
        else:
            ctx = tempfile.TemporaryDirectory(prefix="deb2arch-", dir=str(destination))
            _report(progress, 4, f"工作目录：{destination}（输出目录）")

        with ctx as tmp:
            workdir = Path(tmp)
            _report(progress, 8, "读取 control.tar.*")
            control = deb.read_control(workdir)
            fields = control.fields

            package_name = _arch_name(fields.get("package", ""))
            pkgver = map_version(fields.get("version", ""))
            arch = _arch_arch(fields.get("architecture", "any"))
            log: list[str] = []

            _report(progress, 18, "解包 data.tar.* 并映射到 Arch 目录布局")
            staging = workdir / "root"
            # 解压后的体积 ≈ .PKGINFO 里的 Installed-Size（KB），留 30% 余量
            installed_kb = 0
            try:
                installed_kb = int(fields.get("installed-size", "0") or 0)
            except ValueError:
                installed_kb = 0
            needed = int(installed_kb * 1024 * 1.3) if installed_kb else 0
            if needed:
                _check_space(workdir, needed, "解包")

            # 18%~64% 分成两段：解压 data.tar.* 占 18~34%，解包写文件占 34~64%
            decompress_throttle = _ProgressThrottle(progress, 18, 16)
            extract_throttle = _ProgressThrottle(progress, 34, 30)

            def decompress_progress(done: int, total: int) -> None:
                decompress_throttle.update(done, total, "解压 {done} / {total}")

            def extract_progress(done: int, total: int) -> None:
                extract_throttle.update(done, total, "解包 {done} / {total}")

            _report(progress, 18, "解压 data.tar.*")
            deb.extract_data(
                workdir,
                staging,
                lambda message: _collect(log, message),
                progress=extract_progress,
                decompress_progress=decompress_progress,
            )
            _report(progress, 64, "解包完成")
            from converters.settings_store import read_setting

            if read_setting(self.info.id, WAYLAND_IME_SPEC):
                enable_electron_wayland_ime(
                    staging, lambda message: _collect(log, message)
                )

            _report(progress, 66, "转换依赖映射")
            dep_map = load_dependency_map()
            warnings: list[str] = []
            depends = parse_dependency_field(
                _join_fields(fields, "pre-depends", "depends"),
                dep_map,
                warnings,
                unmapped=self.unmapped_policy(),
            )
            optdepends = parse_optional_field(
                _join_fields(fields, "recommends", "suggests"),
                dep_map,
                warnings,
                unmapped=self.unmapped_policy(),
            )
            provides = parse_provides_field(fields.get("provides", ""), dep_map, warnings)
            conflicts = parse_conflict_field(
                _join_fields(fields, "conflicts", "breaks"), dep_map, warnings
            )
            replaces = parse_conflict_field(fields.get("replaces", ""), dep_map, warnings)

            backup = [_map_backup_path(path) for path in control.conffiles]
            for script in control.scripts:
                _collect(log, f"警告：跳过 Debian 维护脚本 {script}（首版不转换安装脚本）")

            for warning in warnings:
                _collect(log, f"警告：{warning}")

            description = (fields.get("description") or "").splitlines()
            pkgdesc = description[0].strip() if description else package_name
            _report(progress, 74, "读取许可证信息")
            license_name = _find_license(staging, package_name)
            if not license_name:
                _collect(log, "提示：未在 copyright 中找到 License 字段")

            metadata = ArchPackageMetadata(
                pkgname=package_name,
                pkgver=pkgver,
                pkgdesc=pkgdesc,
                arch=arch,
                packager=fields.get("maintainer", "deb2arch <deb2arch@localhost>"),
                url=fields.get("homepage", ""),
                license=license_name or "unknown",
                depends=depends,
                optdepends=optdepends,
                provides=provides,
                conflicts=conflicts,
                replaces=replaces,
                backup=backup,
                builddate=int(time.time()),
            )

            _report(progress, 78, "整理软件包元数据")
            _report(progress, 80, "生成 .PKGINFO 与 .MTREE")
            _collect(log, f"包名：{package_name}")
            _collect(log, f"版本：{pkgver}")
            _collect(log, f"架构：{arch}")
            _collect(log, f"依赖：{', '.join(depends) if depends else '无'}")
            for line in log:
                _report(progress, 80, line)

            if output_format == FOLDER_FORMAT:
                output = build_arch_folder(
                    staging,
                    destination,
                    metadata,
                    lambda message: _collect(log, message),
                    progress=lambda percent, message: _report(progress, percent, message),
                )
            else:
                output = build_arch_package(
                    staging,
                    destination,
                    metadata,
                    lambda message: _collect(log, message),
                    temp_dir=workdir,
                    progress=lambda percent, message: _report(progress, percent, message),
                    compression_level=level,
                )
                # 界面允许用户在保存对话框里自定义输出文件名，这里按需改名
                requested = str(overrides.get("output_path") or "").strip()
                if requested:
                    target = Path(requested).expanduser().resolve()
                    if target != Path(output).resolve():
                        target.parent.mkdir(parents=True, exist_ok=True)
                        if target.exists():
                            target.unlink()
                        Path(output).replace(target)
                        output = target

            # 临时目录里是解包出来的完整文件树，删除本身也要时间；
            # 放在 100% 之前上报，避免界面在「快完成」时卡住不动。
            _report(progress, 99, "清理临时文件")
            # 先把临时 tar 与解包目录删掉，加快 TemporaryDirectory 的收尾
            shutil.rmtree(staging, ignore_errors=True)

        _report(progress, 100, f"完成：{output}")
        return output


CONVERTER = DebToArchConverter()


def _split_maintainer(value: str) -> tuple[str, str]:
    """把 "Name <mail@example.com>" 拆成 (名字, 邮箱)。"""
    match = re.match(r"\s*(.*?)\s*<([^>]+)>", value or "")
    if match:
        return match.group(1).strip(), match.group(2).strip()
    return (value or "").strip(), ""


def _dependency_entries(
    value: str, mapping: dict[str, str], warnings: list[str]
) -> list[DependencyEntry]:
    """把依赖字段解析成带映射状态的条目，供界面逐条展示。"""
    entries: list[DependencyEntry] = []
    for token in (part.strip() for part in value.split(",") if part.strip()):
        name = first_dependency_name(token)
        if not name:
            continue
        target = mapping.get(name, name)
        constraint_match = re.search(r"\(([^)]*)\)", token)
        constraint = constraint_match.group(1).strip() if constraint_match else ""
        note = ""
        if constraint:
            note = f"版本约束 {constraint} 未写入 Arch 依赖"
            warnings.append(f"已忽略 Debian 版本约束：{token}")
        entries.append(
            DependencyEntry(
                source=name,
                target=target,
                mapped=name in mapping,
                constraint=constraint,
                note=note,
            )
        )
    return entries


def _collect(messages: list[str], message: str) -> None:
    messages.append(message)


def _join_fields(fields: dict[str, str], *names: str) -> str:
    return ", ".join(fields[name] for name in names if fields.get(name))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="DEB → Arch Linux 转换器")
    parser.add_argument("source", help="输入 .deb 文件")
    parser.add_argument("-o", "--output", default=".", help="输出目录（默认当前目录）")
    parser.add_argument(
        "-w",
        "--workdir",
        default=None,
        help="临时解包目录（默认放在输出目录内；请勿指向 /tmp 这类内存盘）",
    )
    args = parser.parse_args(argv)

    def progress(percent: int, message: str) -> None:
        print(f"[{percent:3d}%] {message}")

    try:
        output = DebToArchConverter().convert(
            Path(args.source),
            Path(args.output),
            progress,
            Path(args.workdir) if args.workdir else None,
        )
    except OSError as exc:
        if getattr(exc, "errno", None) == 28:
            print(
                "转换失败：磁盘空间不足。\n"
                "  请确认输出目录所在磁盘有足够空间，"
                "或用 -w 指定空间更大的临时目录。"
            )
        else:
            print(f"转换失败：{exc}")
        return 1
    except Exception as exc:
        print(f"转换失败：{exc}")
        return 1
    print(f"输出：{output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
