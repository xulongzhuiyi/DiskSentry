from __future__ import annotations

import os
import stat as stat_module
from dataclasses import dataclass

from .sanitize import is_sensitive_name


class PathError(ValueError):
    """路径非法或越界。"""


@dataclass(frozen=True)
class Policy:
    name: str
    paths: tuple[str, ...]
    reason: str
    allow_read: bool = True
    allow_cleanup: bool = False
    allow_bulk_root: bool = False


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str
    policy: str | None = None


# 不可移除的默认保护策略。配置只能追加 extra_protected，不能删除这些项。
DEFAULT_POLICIES: tuple[Policy, ...] = (
    Policy(
        "virtual_fs",
        ("/proc", "/sys", "/dev", "/run", "/snap"),
        "虚拟/特殊文件系统，禁止扫描、统计与清理",
        allow_read=False,
    ),
    Policy(
        "wpcache",
        ("/www/cache/wpcache",),
        "永久保护：仅允许只读统计；禁止清理、删除、移动、改名或修改",
    ),
    Policy(
        "wwwroot",
        ("/www/wwwroot",),
        "网站业务内容禁止作为批量清理根路径，上传/媒体/附件禁止按年龄或大小自动删除",
    ),
    Policy(
        "mysql_data",
        ("/www/server/data", "/var/lib/mysql", "/var/lib/mariadb"),
        "MySQL/MariaDB 数据目录禁止普通文件删除，须使用数据库维护机制",
    ),
    Policy(
        "mysql_runtime",
        ("/www/server/mysql",),
        "数据库运行环境禁止自动清理",
    ),
    Policy(
        "hids",
        ("/www/server/panel/data/hids_data",),
        "HIDS 核心数据/事件库禁止直接清理，须先识别产品与官方维护方式",
    ),
    Policy(
        "panel_data",
        ("/www/server/panel/data",),
        "宝塔面板数据目录禁止自动清理",
    ),
    Policy(
        "backups",
        ("/www/backup", "/www/server/panel/backup"),
        "备份不能仅凭日期或数量删除，须确认有效性、恢复链与保留策略",
    ),
    Policy(
        "recycle_bin",
        ("/.Recycle_bin", "/www/.Recycle_bin"),
        "回收站是恢复区域，禁止自动清理；须人工确认后再处理",
    ),
    Policy(
        "swap",
        ("/www/swap", "/swap.img", "/swapfile"),
        "Swap 文件禁止自动清理",
    ),
    Policy(
        "certs",
        ("/www/server/panel/vhost/cert", "/etc/letsencrypt", "/etc/ssl"),
        "SSL 证书/私钥禁止自动删除",
    ),
    Policy(
        "ssh",
        ("/root/.ssh", "/etc/ssh"),
        "SSH 配置与密钥禁止自动删除",
    ),
    Policy(
        "system",
        (
            "/etc",
            "/boot",
            "/usr",
            "/lib",
            "/lib64",
            "/bin",
            "/sbin",
            "/var/lib",
            "/var/lib/docker",
        ),
        "系统/服务配置、运行环境与数据禁止自动删除",
    ),
    Policy(
        "journald",
        ("/var/log/journal",),
        "journald 日志须使用 journalctl --vacuum-size 管理，禁止直接删除",
    ),
    Policy(
        "atop",
        ("/var/log/atop",),
        "atop 日志由其自身轮转管理，禁止直接删除",
    ),
    Policy(
        "package_cache",
        ("/var/cache/apt",),
        "APT 缓存须使用 apt clean 管理，禁止直接删除",
    ),
    Policy(
        "system_backups",
        ("/var/backups",),
        "系统备份禁止自动删除",
    ),
    Policy(
        "server_runtime",
        ("/www/server",),
        "服务器运行环境与宝塔面板数据禁止自动清理",
    ),
    Policy(
        "user_data",
        ("/home", "/root"),
        "用户数据与不明用途文件默认保留，禁止自动删除",
    ),
)

# 不能作为批量清理根路径的宽泛目录（清理必须指向更具体的子目录）。
BROAD_ROOTS: frozenset[str] = frozenset(
    {
        "/",
        "/var",
        "/var/log",
        "/usr",
        "/home",
        "/root",
        "/www",
        "/www/wwwroot",
        "/www/cache",
        "/etc",
        "/boot",
        "/opt",
        "/srv",
        "/data",
        "/mnt",
        "/tmp",
        "/run",
        "/sys",
        "/proc",
        "/dev",
        "/snap",
        "/lib",
        "/lib64",
        "/bin",
        "/sbin",
    }
)

# MCP 默认拒绝访问的路径（即使 allowlist 包含其父目录）。
MCP_DENY_ROOTS: tuple[str, ...] = (
    "/etc",
    "/root",
    "/boot",
    "/usr",
    "/lib",
    "/lib64",
    "/bin",
    "/sbin",
    "/proc",
    "/sys",
    "/dev",
    "/run",
    "/var/lib",
)


def normalize(path: str) -> str:
    if not isinstance(path, str):
        raise PathError("路径必须是字符串")
    if "\x00" in path:
        raise PathError("路径包含非法空字符")
    if not path.startswith("/"):
        raise PathError(f"路径必须是绝对路径: {path!r}")
    normalized = os.path.normpath(path)
    if not normalized.startswith("/"):
        raise PathError(f"路径规范化后越界: {path!r}")
    if normalized != "/":
        normalized = normalized.rstrip("/")
    return normalized


def realpath(path: str) -> str:
    return normalize(os.path.realpath(normalize(path)))


def is_within(child: str, parent: str) -> bool:
    child = normalize(child)
    parent = normalize(parent)
    if parent == "/":
        return True
    return child == parent or child.startswith(parent + "/")


def is_strict_ancestor(ancestor: str, descendant: str) -> bool:
    ancestor = normalize(ancestor)
    descendant = normalize(descendant)
    return ancestor != descendant and is_within(descendant, ancestor)


class PathGuard:
    """对保护路径、批量根、符号链接与路径穿越做代码级校验。"""

    def __init__(self, extra_protected: tuple[str, ...] = ()) -> None:
        policies = list(DEFAULT_POLICIES)
        if extra_protected:
            policies.append(
                Policy(
                    "extra_protected",
                    tuple(normalize(p) for p in extra_protected),
                    "额外保护路径（项目/测试配置）",
                )
            )
        self.policies: tuple[Policy, ...] = tuple(policies)
        self._protected_paths: tuple[str, ...] = tuple(
            p for policy in self.policies for p in policy.paths
        )
        self._default_protected_paths: tuple[str, ...] = tuple(
            p for policy in self.policies if policy.name != "extra_protected" for p in policy.paths
        )
        self._protected_realpaths: dict[str, str] = {
            protected: realpath(protected) for protected in self._protected_paths
        }

    def matching_policies(self, path: str) -> list[Policy]:
        path = normalize(path)
        real = realpath(path)
        matched: list[Policy] = []
        for policy in self.policies:
            for protected in policy.paths:
                protected_real = self._protected_realpaths[protected]
                if is_within(path, protected) or is_within(real, protected_real):
                    matched.append(policy)
                    break
        return matched

    def is_protected(self, path: str) -> bool:
        return any(not policy.allow_cleanup for policy in self.matching_policies(path))

    def is_ancestor_of_protected(self, path: str, *, include_extra: bool = True) -> bool:
        path = normalize(path)
        protected_paths = self._protected_paths if include_extra else self._default_protected_paths
        return any(is_strict_ancestor(path, protected) for protected in protected_paths)

    def check_read(self, path: str) -> Decision:
        path = normalize(path)
        for policy in self.matching_policies(path):
            if not policy.allow_read:
                return Decision(False, policy.reason, policy.name)
        return Decision(True, "允许只读统计")

    def check_cleanup(self, path: str) -> Decision:
        path = normalize(path)
        if path == "/":
            return Decision(False, "根目录禁止清理", "root")
        try:
            entry_stat = os.lstat(path)
        except OSError:
            entry_stat = None
        if entry_stat is not None:
            if stat_module.S_ISDIR(entry_stat.st_mode):
                return Decision(False, "目录本身不允许作为清理候选（只允许具体文件）", "directory")
            if stat_module.S_ISLNK(entry_stat.st_mode):
                return Decision(False, "符号链接禁止作为清理候选", "symlink")
            if not stat_module.S_ISREG(entry_stat.st_mode):
                return Decision(False, "非普通文件禁止作为清理候选", "not_regular_file")
        if is_sensitive_name(os.path.basename(path)):
            return Decision(
                False, "敏感文件（密钥/证书/配置/备份/数据）禁止自动删除", "sensitive_name"
            )
        for policy in self.matching_policies(path):
            if not policy.allow_cleanup:
                return Decision(False, policy.reason, policy.name)
        if self.is_ancestor_of_protected(path):
            return Decision(
                False, "该路径是保护路径的祖先，清理会波及保护内容", "protected_ancestor"
            )
        return Decision(True, "允许作为候选（仍需人工审批，当前不执行）")

    def check_bulk_root(self, path: str) -> Decision:
        path = normalize(path)
        if path in BROAD_ROOTS:
            return Decision(False, f"{path} 过于宽泛，不能作为批量清理根路径", "broad_root")
        if os.path.islink(path):
            return Decision(False, "规则根路径不能是符号链接", "symlink_root")
        for policy in self.matching_policies(path):
            if not policy.allow_bulk_root:
                return Decision(False, policy.reason, policy.name)
        if self.is_ancestor_of_protected(path, include_extra=False):
            return Decision(False, "规则根是保护路径的祖先，可能波及保护内容", "protected_ancestor")
        return Decision(True, "允许作为规则根（仍需逐文件保护校验）")

    def check_mcp_path(self, path: str, allowed_roots: tuple[str, ...]) -> Decision:
        path = normalize(path)
        if path == "/":
            return Decision(True, "允许只读根目录统计（结果仍受 MCP 拒绝路径过滤）")
        if not allowed_roots:
            return Decision(False, "MCP 未配置允许根目录", "mcp_allowlist")
        if not any(is_within(path, root) for root in allowed_roots):
            return Decision(False, "路径不在 MCP 允许根目录内", "mcp_allowlist")
        real = realpath(path)
        if not any(is_within(real, realpath(root)) for root in allowed_roots):
            return Decision(False, "路径解析后越出 MCP 允许根目录", "mcp_symlink_escape")
        for denied in MCP_DENY_ROOTS:
            if is_within(path, denied) or is_within(real, denied):
                return Decision(False, f"MCP 不允许访问 {denied}", "mcp_deny")
        return Decision(True, "允许只读访问")
