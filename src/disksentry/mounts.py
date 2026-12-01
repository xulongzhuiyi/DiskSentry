from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass

from .paths import normalize

VIRTUAL_FSTYPES: frozenset[str] = frozenset(
    {
        "proc",
        "sysfs",
        "devtmpfs",
        "devpts",
        "devfs",
        "fdesc",
        "kernfs",
        "tmpfs",
        "cgroup",
        "cgroup2",
        "pstore",
        "bpf",
        "configfs",
        "debugfs",
        "tracefs",
        "securityfs",
        "fusectl",
        "mqueue",
        "hugetlbfs",
        "rpc_pipefs",
        "nsfs",
        "efivarfs",
        "ramfs",
        "rootfs",
        "autofs",
        "overlay",
        "squashfs",
        "binfmt_misc",
        "selinuxfs",
        "apparmorfs",
        "sunrpc",
        "nfsd",
        "fuse.lxcfs",
        "fuse.gvfsd-fuse",
        "fuse.portal",
        "fuse.snapfuse",
    }
)

_MOUNTINFO_RE = re.compile(r"^\s*(\S+)\s+on\s+(.+?)\s+\(([^,)]+)")


@dataclass(frozen=True)
class Mount:
    mountpoint: str
    fstype: str
    source: str = ""

    @property
    def is_virtual(self) -> bool:
        return self.fstype in VIRTUAL_FSTYPES


def _unescape_mount_field(value: str) -> str:
    # mountinfo 用八进制转义空格、制表符、换行与反斜杠
    replacements = {"\\040": " ", "\\011": "\t", "\\012": "\n", "\\134": "\\"}
    for escaped, plain in replacements.items():
        value = value.replace(escaped, plain)
    return value


def read_mountinfo(path: str = "/proc/self/mountinfo") -> list[Mount]:
    mounts: list[Mount] = []
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                parts = line.rstrip("\n").split(" ")
                try:
                    separator = parts.index("-")
                except ValueError:
                    continue
                if separator + 2 >= len(parts):
                    continue
                mountpoint = _unescape_mount_field(parts[4])
                fstype = parts[separator + 1]
                source = _unescape_mount_field(parts[separator + 2])
                mounts.append(Mount(normalize(mountpoint), fstype, source))
    except OSError:
        return []
    return mounts


def read_mount_command() -> list[Mount]:
    try:
        result = subprocess.run(
            ["mount"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    mounts: list[Mount] = []
    for line in result.stdout.splitlines():
        match = _MOUNTINFO_RE.match(line)
        if not match:
            continue
        source, mountpoint, fstype = match.groups()
        try:
            mounts.append(Mount(normalize(mountpoint), fstype, source))
        except Exception:
            continue
    return mounts


def list_mounts() -> list[Mount]:
    mounts = read_mountinfo()
    if mounts:
        return mounts
    mounts = read_mount_command()
    if mounts:
        return mounts
    return [Mount("/", "unknown", "")]


class MountTable:
    def __init__(self, mounts: list[Mount] | None = None) -> None:
        self.mounts = sorted(
            mounts if mounts is not None else list_mounts(),
            key=lambda m: len(m.mountpoint),
            reverse=True,
        )

    def mount_for(self, path: str) -> Mount | None:
        path = normalize(path)
        for mount in self.mounts:
            if path == mount.mountpoint or path.startswith(mount.mountpoint.rstrip("/") + "/"):
                return mount
        return None

    def is_virtual_path(self, path: str) -> bool:
        mount = self.mount_for(path)
        return bool(mount and mount.is_virtual)
