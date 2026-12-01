from __future__ import annotations

import argparse
import sqlite3
import time
from datetime import datetime
from pathlib import Path


def backup_database(source: Path, target: Path) -> None:
    source_conn = sqlite3.connect(f"file:{source}?mode=ro", uri=True, timeout=30)
    target_conn = sqlite3.connect(target)
    try:
        with target_conn:
            source_conn.backup(target_conn)
    finally:
        target_conn.close()
        source_conn.close()


def prune(directory: Path, keep_days: int) -> None:
    cutoff = time.time() - keep_days * 86400
    for path in directory.glob("*.sqlite3"):
        if path.stat().st_mtime < cutoff:
            path.unlink()


def main() -> int:
    parser = argparse.ArgumentParser(description="Back up DiskSentry SQLite databases.")
    parser.add_argument(
        "--source", default="backend/data", help="Directory containing .sqlite3/.db files."
    )
    parser.add_argument("--output", default="backups", help="Backup output directory.")
    parser.add_argument(
        "--keep-days", type=int, default=14, help="Delete backups older than this."
    )
    args = parser.parse_args()

    source_dir = Path(args.source).resolve()
    output_dir = Path(args.output).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    databases = sorted(
        path
        for path in source_dir.rglob("*")
        if path.suffix in {".sqlite3", ".db"} and path.is_file()
    )
    if not databases:
        print(f"没有找到数据库文件: {source_dir}")
        return 0

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    for source in databases:
        target = output_dir / f"{source.stem}-{stamp}.sqlite3"
        backup_database(source, target)
        print(f"已备份: {source} -> {target}")

    prune(output_dir, args.keep_days)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
