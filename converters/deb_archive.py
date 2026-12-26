"""Debian .deb（ar 归档）解析与安全解包。"""

from __future__ import annotations

import bz2
import gzip
import io
import lzma
import os
import posixpath
import shutil
import stat
import tarfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Callable

from converters.errors import ConversionError, InvalidDebPackage, UnsafeArchiveMember

AR_MAGIC = b"!<arch>\n"

# Debian 的 /bin /sbin /lib 等目录在 Arch 上已经合并到 /usr
TOP_LEVEL_REMAP = {
    "bin": "usr/bin",
    "sbin": "usr/sbin",
    "lib": "usr/lib",
    "lib64": "usr/lib",
    "lib32": "usr/lib32",
}

Logger = Callable[[str], None]
# (已完成量, 总量) -> None，用于上报解包进度
ProgressFn = Callable[[int, int], None]


@dataclass(frozen=True)
class ArMember:
    name: str
    offset: int
    size: int


@dataclass
class DebianControl:
    fields: dict[str, str]
    conffiles: list[str]
    scripts: dict[str, str]  # 脚本名 -> 内容（preinst/postinst/prerm/postrm）


def _normalize_member_name(name: str) -> str:
    """把 tar 成员名规范化成相对路径；拒绝绝对路径与 ..。"""
    name = name.replace("\\", "/")
    pure = PurePosixPath(name)
    if pure.is_absolute():
        raise UnsafeArchiveMember(f"归档中包含绝对路径：{name}")
    parts = [part for part in pure.parts if part not in ("", ".")]
    if any(part == ".." for part in parts):
        raise UnsafeArchiveMember(f"归档中包含可疑路径：{name}")
    return "/".join(parts)


def _map_rel_path(rel: str) -> str:
    """把 Debian 顶层目录映射到 Arch 的 usr 布局。"""
    if not rel:
        return rel
    parts = rel.split("/")
    if parts[0] in TOP_LEVEL_REMAP:
        parts[0] = TOP_LEVEL_REMAP[parts[0]]
        return "/".join(parts)
    return rel


def _map_abs_path(path: str) -> str:
    pure = PurePosixPath(path)
    parts = [part for part in pure.parts if part not in ("", "/")]
    if parts and parts[0] in TOP_LEVEL_REMAP:
        parts[0] = TOP_LEVEL_REMAP[parts[0]]
    return "/" + "/".join(parts)


class DebArchive:
    """读取 ar 格式的 .deb；不依赖 dpkg-deb。"""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        if not self.path.is_file():
            raise FileNotFoundError(self.path)
        self.members: list[ArMember] = []
        self._by_name: dict[str, ArMember] = {}
        self._parse()

    # ------------------------------------------------------------------ 解析
    def _parse(self) -> None:
        with self.path.open("rb") as fp:
            if fp.read(8) != AR_MAGIC:
                raise InvalidDebPackage("不是 ar 归档（缺少 !<arch> 头）")

            while True:
                header = fp.read(60)
                if not header:
                    break
                if len(header) != 60:
                    raise InvalidDebPackage("ar 成员头不完整")
                name_raw = header[0:16].decode("utf-8", "replace").strip()
                if not name_raw:
                    break
                try:
                    size = int(header[48:58].decode("ascii").strip())
                except ValueError as exc:
                    raise InvalidDebPackage(f"ar 成员大小无效：{name_raw}") from exc

                name = name_raw.rstrip("/")
                offset = fp.tell()
                # GNU 长文件名表 / 符号表，Debian 包用不到，跳过内容
                if name not in ("//", "/"):
                    member = ArMember(name=name, offset=offset, size=size)
                    self.members.append(member)
                    self._by_name.setdefault(name, member)
                fp.seek(size + (size % 2), os.SEEK_CUR)

        if not self.members:
            raise InvalidDebPackage("ar 归档为空")

        debian_binary = self._by_name.get("debian-binary")
        if debian_binary is None:
            raise InvalidDebPackage("缺少 debian-binary 成员")
        version = self.read_member(debian_binary)[:32].strip()
        if not version.startswith(b"2.0"):
            raise InvalidDebPackage(f"不支持的 deb 格式版本：{version!r}")

        if self.control_member is None or self.data_member is None:
            raise InvalidDebPackage("缺少 control.tar.* 或 data.tar.* 成员")

    # -------------------------------------------------------------- 成员读取
    @property
    def control_member(self) -> ArMember | None:
        for member in self.members:
            if member.name.startswith("control.tar"):
                return member
        return None

    @property
    def data_member(self) -> ArMember | None:
        for member in self.members:
            if member.name.startswith("data.tar"):
                return member
        return None

    def read_member(self, member: ArMember) -> bytes:
        with self.path.open("rb") as fp:
            fp.seek(member.offset)
            return fp.read(member.size)

    def copy_member_to(
        self, member: ArMember, destination: Path, progress: ProgressFn | None = None
    ) -> None:
        total = member.size
        done = 0
        with self.path.open("rb") as src, destination.open("wb") as dst:
            src.seek(member.offset)
            remaining = total
            while remaining > 0:
                chunk = src.read(min(1024 * 1024, remaining))
                if not chunk:
                    raise InvalidDebPackage(f"ar 成员被截断：{member.name}")
                dst.write(chunk)
                remaining -= len(chunk)
                done += len(chunk)
                if progress is not None and total:
                    progress(done, total)

    # -------------------------------------------------------------- 解压 tar
    def materialize_tar(
        self,
        member: ArMember,
        workdir: Path,
        label: str,
        progress: ProgressFn | None = None,
    ) -> Path:
        """把 control.tar.* / data.tar.* 解压成普通 .tar，返回路径。"""
        compressed = workdir / f"{label}.compressed"
        self.copy_member_to(member, compressed, progress)
        tar_path = workdir / f"{label}.tar"
        name = member.name

        if name.endswith(".tar.zst"):
            _zstd_decompress_file(compressed, tar_path, progress)
        elif name.endswith(".tar.xz") or name.endswith(".tar.lzma"):
            _decompress_streaming(lzma.open, compressed, tar_path, progress)
        elif name.endswith(".tar.gz"):
            _decompress_streaming(gzip.open, compressed, tar_path, progress)
        elif name.endswith(".tar.bz2"):
            _decompress_streaming(bz2.open, compressed, tar_path, progress)
        elif name.endswith(".tar"):
            compressed.replace(tar_path)
        else:
            raise ConversionError(f"不支持的压缩格式：{name}")
        return tar_path

    # -------------------------------------------------------------- 读 control
    def read_control(self, workdir: Path) -> DebianControl:
        member = self.control_member
        if member is None:
            raise InvalidDebPackage("缺少 control.tar.*")
        tar_path = self.materialize_tar(member, workdir, "control")
        files: dict[str, bytes] = {}
        with tarfile.open(tar_path, "r:") as tar:
            for item in tar:
                if not item.isfile():
                    continue
                base = PurePosixPath(_normalize_member_name(item.name)).name
                if base in {"control", "conffiles", "preinst", "postinst", "prerm", "postrm", "triggers"}:
                    extracted = tar.extractfile(item)
                    if extracted is not None:
                        files[base] = extracted.read()

        if "control" not in files:
            raise InvalidDebPackage("control.tar.* 中缺少 control 文件")

        control_text = files["control"].decode("utf-8", "replace")
        fields = _parse_control_fields(control_text)
        conffiles = _parse_conffiles(files.get("conffiles", b"").decode("utf-8", "replace"))
        scripts = {
            name: files[name].decode("utf-8", "replace")
            for name in ("preinst", "postinst", "prerm", "postrm")
            if name in files
        }
        return DebianControl(fields=fields, conffiles=conffiles, scripts=scripts)

    # ---------------------------------------------------------------- 解 data
    def extract_data(
        self,
        workdir: Path,
        destination: Path,
        log: Logger,
        progress: ProgressFn | None = None,
        decompress_progress: ProgressFn | None = None,
    ) -> None:
        member = self.data_member
        if member is None:
            raise InvalidDebPackage("缺少 data.tar.*")
        # 解压 data.tar.* 本身也要时间，单独给一个回调，
        # 由调用方决定它占整体进度的哪一段（避免和解包进度互相覆盖）。
        tar_path = self.materialize_tar(
            member, workdir, "data", progress=decompress_progress
        )
        destination.mkdir(parents=True, exist_ok=True)
        _extract_tar_safely(tar_path, destination, log, progress)


def _parse_control_fields(text: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    current: str | None = None
    for line in text.splitlines():
        if not line:
            continue
        if line[0] in " \t":
            if current:
                fields[current] += "\n" + line.strip()
            continue
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        current = key.strip().lower()
        fields[current] = value.strip()
    return fields


def _parse_conffiles(text: str) -> list[str]:
    files: list[str] = []
    for line in text.splitlines():
        path = line.strip()
        if path and not path.startswith("#"):
            files.append(path)
    return files


def _decompress_streaming(opener, source: Path, destination: Path, progress) -> None:
    """按块解压并上报进度（done, total 都以压缩后字节计）。"""
    total = source.stat().st_size
    done = 0
    with opener(source, "rb") as src, destination.open("wb") as dst:
        while True:
            chunk = src.read(512 * 1024)
            if not chunk:
                break
            dst.write(chunk)
            done += len(chunk)
            if progress is not None and total:
                progress(done, total)


def _zstd_decompress_file(
    source: Path, destination: Path, progress=None
) -> None:
    try:
        from compression import zstd  # Python 3.14+

        total = source.stat().st_size
        done = 0
        with zstd.open(source, "rb") as src, destination.open("wb") as dst:
            while True:
                chunk = src.read(512 * 1024)
                if not chunk:
                    break
                dst.write(chunk)
                done += len(chunk)
                if progress is not None and total:
                    progress(done, total)
        return
    except ImportError:
        pass

    try:
        import zstandard  # type: ignore

        with source.open("rb") as src, destination.open("wb") as dst:
            decompressor = zstandard.ZstdDecompressor()
            decompressor.copy_stream(src, dst)
        return
    except ImportError:
        pass

    if shutil.which("zstd") is None:
        raise ConversionError("当前环境缺少 zstd 解压支持，请安装 Python 3.14+、zstandard 或 zstd 命令")
    import subprocess

    with destination.open("wb") as dst:
        result = subprocess.run(["zstd", "-d", "-c", str(source)], stdout=dst, stderr=subprocess.PIPE)
    if result.returncode != 0:
        raise ConversionError(f"zstd 解压失败：{result.stderr.decode('utf-8', 'replace').strip()}")


def _safe_target(root: Path, rel: str) -> Path:
    """确保目标路径留在 root 内，且父级没有符号链接。"""
    current = root
    for part in PurePosixPath(rel).parts:
        current = current / part
        if current.is_symlink():
            raise UnsafeArchiveMember(f"归档路径经过符号链接：{rel}")
    try:
        current.resolve().relative_to(root.resolve())
    except ValueError as exc:
        raise UnsafeArchiveMember(f"归档路径逃逸：{rel}") from exc
    return current


def _extract_tar_safely(
    tar_path: Path,
    root: Path,
    log: Logger,
    progress: ProgressFn | None = None,
) -> None:
    dir_modes: list[tuple[Path, int, float]] = []
    hardlinks: list[tuple[str, str]] = []
    skipped_special = 0

    with tarfile.open(tar_path, "r:") as tar:
        members = tar.getmembers()
        # 用「所有普通文件的总字节数」当分母，进度才有真实意义
        total_bytes = sum(m.size for m in members if m.isfile())
        done_bytes = 0
        if progress is not None:
            progress(0, total_bytes)
        index = 0
        for member in members:
            index += 1
            rel = _normalize_member_name(member.name)
            if not rel:
                continue

            # Debian usrmerge 兼容：根目录 lib/bin/sbin 等只是指向 usr 的符号链接，直接跳过
            if member.issym() and rel in TOP_LEVEL_REMAP:
                old_target = posixpath.normpath(
                    posixpath.join(posixpath.dirname(rel), member.linkname)
                )
                mapped_target = _map_abs_path(old_target).lstrip("/")
                if mapped_target == _map_rel_path(rel):
                    continue

            mapped_rel = _map_rel_path(rel)
            target = _safe_target(root, mapped_rel)

            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                dir_modes.append((target, member.mode, member.mtime))
                continue

            if member.issym():
                link_target = _map_symlink_target(rel, member.linkname)
                target.parent.mkdir(parents=True, exist_ok=True)
                if os.path.lexists(target):
                    if target.is_dir() and not target.is_symlink():
                        raise ConversionError(f"路径冲突（目录与符号链接）：{mapped_rel}")
                    target.unlink()
                os.symlink(link_target, target)
                continue

            if member.islnk():
                hardlinks.append((mapped_rel, _map_rel_path(_normalize_member_name(member.linkname))))
                continue

            if member.isfile():
                target.parent.mkdir(parents=True, exist_ok=True)
                if os.path.lexists(target):
                    raise ConversionError(f"路径冲突：{mapped_rel}")
                extracted = tar.extractfile(member)
                if extracted is None:
                    raise ConversionError(f"无法读取文件：{member.name}")
                # 按块复制：单个大文件也能持续上报进度，而不是整块复制完才跳一次
                with extracted, target.open("wb") as dst:
                    while True:
                        chunk = extracted.read(512 * 1024)
                        if not chunk:
                            break
                        dst.write(chunk)
                        done_bytes += len(chunk)
                        if progress is not None and total_bytes:
                            progress(done_bytes, total_bytes)
                os.chmod(target, member.mode & 0o7777)
                os.utime(target, (member.mtime, member.mtime))
                if progress is not None and total_bytes:
                    progress(done_bytes, total_bytes)
                continue

            skipped_special += 1
            log(f"警告：跳过特殊文件 {member.name}（设备/FIFO）")

    for mapped_rel, link_rel in hardlinks:
        target = _safe_target(root, mapped_rel)
        source = _safe_target(root, link_rel)
        target.parent.mkdir(parents=True, exist_ok=True)
        if os.path.lexists(target):
            raise ConversionError(f"硬链接路径冲突：{mapped_rel}")
        if source.exists():
            os.link(source, target)
        else:
            log(f"警告：硬链接目标不存在，跳过 {mapped_rel} -> {link_rel}")

    # 目录权限最后设置，避免只读目录阻碍写入
    for path, mode, mtime in sorted(dir_modes, key=lambda item: len(item[0].parts), reverse=True):
        try:
            os.chmod(path, mode & 0o7777)
            os.utime(path, (mtime, mtime))
        except OSError:
            pass

    if skipped_special:
        log(f"共跳过 {skipped_special} 个特殊文件")


def _map_symlink_target(member_rel: str, link_target: str) -> str:
    """把 Debian 布局下的符号链接目标映射到新的 usr 布局（统一输出绝对目标）。"""
    if link_target.startswith("/"):
        return _map_abs_path(link_target)
    old_abs = posixpath.normpath(
        posixpath.join("/" + posixpath.dirname(member_rel), link_target)
    )
    return _map_abs_path(old_abs)
