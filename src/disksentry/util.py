from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import re

UNITS = {
    "B": 1,
    "K": 1024,
    "KB": 1024,
    "KIB": 1024,
    "M": 1024**2,
    "MB": 1024**2,
    "MIB": 1024**2,
    "G": 1024**3,
    "GB": 1024**3,
    "GIB": 1024**3,
    "T": 1024**4,
    "TB": 1024**4,
    "TIB": 1024**4,
    "P": 1024**5,
    "PB": 1024**5,
    "PIB": 1024**5,
}

_SIZE_RE = re.compile(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*([A-Za-z]*)\s*$")

CATEGORY_SUFFIXES: dict[str, set[str]] = {
    "logs": {".log", ".err", ".out"},
    "archives": {".gz", ".tgz", ".zip", ".tar", ".bz2", ".xz", ".zst", ".7z", ".rar", ".lz4"},
    "images": {
        ".jpg",
        ".jpeg",
        ".png",
        ".gif",
        ".webp",
        ".bmp",
        ".tiff",
        ".tif",
        ".svg",
        ".heic",
        ".ico",
    },
    "video": {".mp4", ".mov", ".mkv", ".avi", ".flv", ".wmv", ".webm", ".m4v", ".mpg", ".mpeg"},
    "audio": {".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a", ".wma"},
    "documents": {
        ".pdf",
        ".doc",
        ".docx",
        ".xls",
        ".xlsx",
        ".ppt",
        ".pptx",
        ".txt",
        ".md",
        ".rtf",
        ".odt",
        ".ods",
        ".odp",
    },
    "code": {
        ".py",
        ".js",
        ".ts",
        ".jsx",
        ".tsx",
        ".php",
        ".html",
        ".htm",
        ".css",
        ".scss",
        ".less",
        ".json",
        ".xml",
        ".yaml",
        ".yml",
        ".toml",
        ".ini",
        ".conf",
        ".cfg",
        ".sh",
        ".bash",
        ".go",
        ".rs",
        ".java",
        ".c",
        ".h",
        ".cc",
        ".cpp",
        ".hpp",
        ".vue",
        ".rb",
        ".pl",
        ".lua",
    },
    "data": {
        ".db",
        ".sqlite",
        ".sqlite3",
        ".sql",
        ".csv",
        ".tsv",
        ".dump",
        ".parquet",
        ".jsonl",
        ".ndjson",
        ".mdb",
    },
    "cache": {".cache", ".tmp", ".temp"},
    "binary": {
        ".so",
        ".a",
        ".o",
        ".bin",
        ".elf",
        ".exe",
        ".dll",
        ".dylib",
        ".deb",
        ".rpm",
        ".dmg",
        ".iso",
        ".img",
    },
}

_SUFFIX_TO_CATEGORY: dict[str, str] = {}
for _cat, _suffixes in CATEGORY_SUFFIXES.items():
    for _suffix in _suffixes:
        _SUFFIX_TO_CATEGORY.setdefault(_suffix, _cat)

MTIME_BUCKETS = ("0-7d", "8-30d", "31-90d", "91-180d", "181-365d", ">365d", "unknown")


def utc_now() -> _dt.datetime:
    return _dt.datetime.now(_dt.timezone.utc)


def iso_now() -> str:
    return utc_now().isoformat(timespec="seconds")


def iso_from_ts(ts: float | None) -> str | None:
    if ts is None:
        return None
    try:
        return _dt.datetime.fromtimestamp(ts, _dt.timezone.utc).isoformat(timespec="seconds")
    except (OverflowError, OSError, ValueError):
        return None


def human_bytes(n: int | float | None) -> str:
    if n is None:
        return "-"
    value = float(n)
    sign = "-" if value < 0 else ""
    value = abs(value)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB", "PiB"):
        if value < 1024 or unit == "PiB":
            if unit == "B":
                return f"{sign}{int(value)} B"
            return f"{sign}{value:.1f} {unit}"
        value /= 1024
    return f"{sign}{value:.1f} PiB"


def parse_size(text: str | int) -> int:
    if isinstance(text, int):
        if text < 0:
            raise ValueError("大小不能为负")
        return text
    match = _SIZE_RE.match(str(text))
    if not match:
        raise ValueError(f"无法解析大小: {text!r}（示例: 100M、1GiB、1048576）")
    number = float(match.group(1))
    unit = (match.group(2) or "B").upper()
    if unit not in UNITS:
        raise ValueError(f"未知大小单位: {unit}")
    return int(number * UNITS[unit])


def file_category(name: str) -> str:
    lower = name.lower()
    if lower.endswith(".log") or ".log." in lower:
        return "logs"
    # 复合压缩后缀优先（例如 .tar.gz）
    if lower.endswith(".tar.gz"):
        return "archives"
    suffix = os.path.splitext(lower)[1]
    return _SUFFIX_TO_CATEGORY.get(suffix, "other")


def mtime_bucket(mtime: float | None, now: float | None = None) -> str:
    if mtime is None or mtime <= 0:
        return "unknown"
    now = now if now is not None else utc_now().timestamp()
    age_days = max(0.0, (now - mtime) / 86400.0)
    if age_days <= 7:
        return "0-7d"
    if age_days <= 30:
        return "8-30d"
    if age_days <= 90:
        return "31-90d"
    if age_days <= 180:
        return "91-180d"
    if age_days <= 365:
        return "181-365d"
    return ">365d"


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def canonical_json(obj: object) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def dumps(obj: object, indent: int | None = 2) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=indent, default=str)


def load_json(text: str | None, default: object = None) -> object:
    if not text:
        return default
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return default


def severity_rank(severity: str) -> int:
    return {"info": 0, "warning": 1, "critical": 2}.get(severity, 0)


def hostname() -> str:
    try:
        return os.uname().nodename
    except AttributeError:  # pragma: no cover - Windows
        return os.environ.get("COMPUTERNAME", "unknown")
