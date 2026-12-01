from __future__ import annotations

import argparse
import sys
from typing import Any

from . import __version__
from .anomaly import detect, thresholds_from_config, to_dict
from .candidates import candidates_to_dict, collect_candidates
from .mcp_server import DEFAULT_ALLOWED_ROOTS, McpServer
from .paths import PathError, PathGuard, normalize
from .preview import build_plan
from .reports import (
    compare_runs,
    md_table,
    render_ai_summary,
    render_compare_markdown,
    render_json,
    render_markdown,
    render_plan_markdown,
)
from .rules import RuleError, load_config
from .scanner import ScannerError, disk_summary, find_large_files, inspect_path, scan_tree
from .storage import Storage
from .util import dumps, human_bytes, iso_from_ts, parse_size

_THRESHOLD_FLAGS = (
    ("--disk-warn-pct", "磁盘预警阈值（百分比）"),
    ("--disk-critical-pct", "磁盘严重阈值（百分比）"),
    ("--dir-growth-min-bytes", "目录增长最小绝对增量（字节）"),
    ("--dir-growth-pct", "目录增长最小百分比"),
    ("--new-dir-min-bytes", "新增大目录阈值（字节）"),
    ("--log-growth-min-bytes", "日志增长阈值（字节）"),
)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="disksentry",
        description="只读磁盘监控、快照、异常检测与 Dry-run 清理预览",
    )
    parser.add_argument("--version", action="version", version=f"disksentry {__version__}")
    parser.add_argument(
        "--db", default=None, help="SQLite 路径（默认 $XDG_DATA_HOME/disksentry/disksentry.db）"
    )
    parser.add_argument("--config", default=None, help="规则配置路径（默认 config/rules.toml）")
    parser.add_argument("--quiet", action="store_true", help="只输出必要结果")

    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init", help="初始化 SQLite 数据库")
    init.add_argument("--show-config", action="store_true", help="打印默认配置路径")

    disk = sub.add_parser("disk", help="磁盘/挂载点概览")
    disk.add_argument("--json", action="store_true", dest="json")

    scan = sub.add_parser("scan", help="只读扫描并保存快照")
    scan.add_argument("--root", action="append", default=None, help="扫描根（可重复，默认 /）")
    scan.add_argument("--depth", type=int, default=2, help="向下展开的目录层数（默认 2）")
    scan.add_argument("--max-entries", type=int, default=200_000, help="最大访问条目数（0=不限）")
    scan.add_argument("--time-budget", type=float, default=120.0, help="时间预算秒（0=不限）")
    scan.add_argument(
        "--exclude", action="append", default=None, help="额外排除路径或 glob（可重复）"
    )
    scan.add_argument("--cross-filesystem", action="store_true", help="允许跨文件系统（默认否）")
    scan.add_argument("--summary-depth", type=int, default=3, help="保存目录摘要的深度（默认 3）")
    scan.add_argument(
        "--summary-min-size", default="1G", help="超过该大小的目录也保存摘要（默认 1G）"
    )
    scan.add_argument(
        "--max-dir-rows", type=int, default=5000, help="单次快照目录摘要上限（默认 5000）"
    )
    scan.add_argument("--large-top", type=int, default=100, help="保存的大文件数量（默认 100）")
    scan.add_argument("--min-large-size", default="100M", help="大文件阈值（默认 100M）")
    scan.add_argument("--no-save", action="store_true", help="只扫描，不写 SQLite")
    scan.add_argument("--json-out", default=None, help="额外输出 JSON 报告路径")
    scan.add_argument("--markdown-out", default=None, help="额外输出 Markdown 报告路径")
    for flag, help_text in _THRESHOLD_FLAGS:
        scan.add_argument(flag, type=float if "pct" in flag else int, default=None, help=help_text)
    scan.add_argument("--json", action="store_true", dest="json")

    top = sub.add_parser("top", help="最新快照的目录占用排行")
    top.add_argument("--run", default="latest", help="快照 ID 或 latest")
    top.add_argument("--limit", type=int, default=20)
    top.add_argument("--prefix", default=None, help="可选路径前缀")
    top.add_argument("--json", action="store_true", dest="json")

    inspect = sub.add_parser("inspect", help="现场深入查看目录（只读）")
    inspect.add_argument("path")
    inspect.add_argument("--depth", type=int, default=1, help="向下展开层数（0-3，默认 1）")
    inspect.add_argument("--limit", type=int, default=100)
    inspect.add_argument("--time-budget", type=float, default=8.0)
    inspect.add_argument("--json", action="store_true", dest="json")

    large = sub.add_parser("large", help="查找大文件（只读）")
    large.add_argument("--root", default="/")
    large.add_argument("--min-size", default="100M")
    large.add_argument("--limit", type=int, default=50)
    large.add_argument("--depth", type=int, default=64)
    large.add_argument("--time-budget", type=float, default=20.0)
    large.add_argument("--json", action="store_true", dest="json")

    snapshot = sub.add_parser("snapshot", help="快照列表/查看/比较")
    snap_sub = snapshot.add_subparsers(dest="snapshot_command", required=True)
    snap_list = snap_sub.add_parser("list")
    snap_list.add_argument("--limit", type=int, default=20)
    snap_list.add_argument("--json", action="store_true", dest="json")
    snap_show = snap_sub.add_parser("show")
    snap_show.add_argument("run", default="latest", nargs="?")
    snap_show.add_argument("--json", action="store_true", dest="json")
    snap_compare = snap_sub.add_parser("compare")
    snap_compare.add_argument("current", help="当前快照 ID")
    snap_compare.add_argument("baseline", help="基线快照 ID")
    snap_compare.add_argument("--limit", type=int, default=50)
    snap_compare.add_argument("--json", action="store_true", dest="json")

    anomaly = sub.add_parser("anomaly", help="异常检测（本地，不调用 AI）")
    anomaly.add_argument("--run", default="latest")
    anomaly.add_argument("--baseline", default="previous", help="previous 或快照 ID")
    anomaly.add_argument("--limit", type=int, default=100)
    for flag, help_text in _THRESHOLD_FLAGS:
        anomaly.add_argument(
            flag, type=float if "pct" in flag else int, default=None, help=help_text
        )
    anomaly.add_argument("--json", action="store_true", dest="json")

    rules = sub.add_parser("rules", help="规则列表/校验")
    rules_sub = rules.add_subparsers(dest="rules_command", required=True)
    rules_list = rules_sub.add_parser("list")
    rules_list.add_argument("--json", action="store_true", dest="json")
    rules_validate = rules_sub.add_parser("validate")
    rules_validate.add_argument("--json", action="store_true", dest="json")

    candidates = sub.add_parser("candidates", help="按规则收集清理候选（Dry-run）")
    candidates.add_argument("--rule", required=True)
    candidates.add_argument("--limit", type=int, default=100)
    candidates.add_argument("--max-entries", type=int, default=200_000)
    candidates.add_argument("--time-budget", type=float, default=30.0)
    candidates.add_argument("--json", action="store_true", dest="json")

    preview = sub.add_parser("preview", help="生成 Dry-run 清理计划（不执行）")
    preview.add_argument("--rule", action="append", required=True, help="规则 ID（可重复）")
    preview.add_argument("--note", default="")
    preview.add_argument("--out", default=None, help="Markdown 计划输出路径")
    preview.add_argument("--max-entries", type=int, default=200_000)
    preview.add_argument("--time-budget", type=float, default=30.0)
    preview.add_argument("--json", action="store_true", dest="json")

    report = sub.add_parser("report", help="生成扫描报告")
    report.add_argument("--run", default="latest")
    report.add_argument("--format", choices=["markdown", "json"], default="markdown")
    report.add_argument("--out", default=None)
    report.add_argument("--ai", action="store_true", help="输出脱敏 AI 摘要（Markdown）")

    mcp = sub.add_parser("mcp", help="启动只读 MCP（stdio）")
    mcp.add_argument("--allowed-root", action="append", default=None, help="允许的只读根（可重复）")
    mcp.add_argument("--max-calls", type=int, default=None)
    mcp.add_argument("--call-seconds", type=float, default=None)

    return parser


def _open_storage(args: argparse.Namespace) -> Storage:
    return Storage(args.db)


def _resolve_run(storage: Storage, spec: str | None) -> int:
    if spec in (None, "", "latest"):
        latest = storage.latest_run()
        if not latest:
            raise ValueError("尚无快照，请先运行 `disksentry scan`")
        return int(latest["id"])
    try:
        run_id = int(spec)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"无效快照 ID: {spec}") from exc
    if not storage.get_run(run_id):
        raise ValueError(f"快照不存在: {run_id}")
    return run_id


def _load_rules(args: argparse.Namespace, guard: PathGuard):
    try:
        return load_config(args.config, guard)
    except RuleError as exc:
        print(f"警告: 规则配置不可用，使用默认异常阈值: {exc}", file=sys.stderr)
        return None


def _thresholds_from_args(args: argparse.Namespace, ruleset):
    thresholds = thresholds_from_config(ruleset.raw if ruleset else None)
    for flag, _ in _THRESHOLD_FLAGS:
        attr = flag.removeprefix("--").replace("-", "_")
        value = getattr(args, attr, None)
        if value is not None:
            setattr(thresholds, attr, value)
    return thresholds


def _write_text(path: str, text: str) -> None:
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    print(f"已写入: {path}", file=sys.stderr)


def _print_json(value: Any) -> None:
    print(dumps(value))


def cmd_init(args: argparse.Namespace) -> int:
    storage = _open_storage(args)
    print(f"数据库: {storage.db_path}")
    if args.show_config:
        from .rules import default_config_path

        print(f"默认配置: {default_config_path()}")
    storage.close()
    return 0


def cmd_disk(args: argparse.Namespace) -> int:
    rows = disk_summary()
    if args.json:
        _print_json([row.__dict__ for row in rows])
        return 0
    print(
        md_table(
            ["挂载点", "文件系统", "总量", "已用", "可用", "使用率"],
            [
                [
                    row.mountpoint,
                    row.fstype,
                    human_bytes(row.total_bytes),
                    human_bytes(row.used_bytes),
                    human_bytes(row.avail_bytes),
                    f"{row.used_pct:.1f}%",
                ]
                for row in rows
            ],
        )
    )
    return 0


def cmd_scan(args: argparse.Namespace) -> int:
    guard = PathGuard()
    roots = args.root or ["/"]
    exclude = tuple(args.exclude or ())
    summary_min = parse_size(args.summary_min_size)
    min_large = parse_size(args.min_large_size)
    storage = _open_storage(args) if not args.no_save else None
    ruleset = _load_rules(args, guard)
    thresholds = _thresholds_from_args(args, ruleset)
    exit_code = 0
    results = []
    for root in roots:
        result = scan_tree(
            guard,
            root,
            depth=args.depth,
            max_entries=args.max_entries,
            time_budget=args.time_budget,
            exclude=exclude,
            one_filesystem=not args.cross_filesystem,
            summary_depth=args.summary_depth,
            summary_min_bytes=summary_min,
            max_dir_rows=args.max_dir_rows,
            large_top=args.large_top,
            min_large_size=min_large,
        )
        results.append(result)
        run_id = None
        if storage:
            run_id = storage.save_scan(result)
            anomalies = detect(storage, run_id, thresholds=thresholds)
            storage.save_anomalies(run_id, anomalies)
        if not args.quiet:
            truncated = "是" if result.truncated else "否"
            print(f"[{root}] 已访问 {result.entries_visited} 条目，截断：{truncated}")
            if result.dirs:
                top = result.dirs[0]
                print(f"  Top: {top.path} {human_bytes(top.total_bytes)}")
            if run_id:
                print(f"  快照 ID: {run_id}")
        if storage and args.json:
            _print_json(render_json(storage, int(run_id)))
        elif args.json:
            _print_json(_result_to_dict(result))
        if args.json_out:
            payload = (
                render_json(storage, int(run_id)) if storage and run_id else _result_to_dict(result)
            )
            _write_text(args.json_out, dumps(payload))
        if args.markdown_out:
            if storage and run_id:
                _write_text(args.markdown_out, render_markdown(storage, int(run_id)))
            else:
                _write_text(args.markdown_out, _result_to_markdown(result))
    if storage:
        storage.close()
    return exit_code


def _result_to_dict(result: Any) -> dict[str, Any]:
    return {
        "root": result.root,
        "started_at": result.started_at,
        "finished_at": result.finished_at,
        "depth": result.depth,
        "entries_visited": result.entries_visited,
        "truncated": result.truncated,
        "truncated_reason": result.truncated_reason,
        "disk": [item.__dict__ for item in result.disk],
        "dirs": [item.__dict__ for item in result.dirs],
        "categories": result.categories,
        "mtime_buckets": result.mtime_buckets,
        "large_files": [item.__dict__ for item in result.large_files],
        "errors": [item.__dict__ for item in result.errors],
        "limitations": result.limitations,
    }


def _result_to_markdown(result: Any) -> str:
    lines = [
        f"# 扫描报告：{result.root}",
        "",
        f"- 时间：{result.started_at} → {result.finished_at}",
        f"- 条目：{result.entries_visited}，截断：{'是' if result.truncated else '否'}",
        "",
        "## 目录 Top",
        "",
        md_table(
            ["路径", "大小", "文件数", "标记"],
            [
                [
                    item.path,
                    human_bytes(item.total_bytes),
                    item.file_count,
                    "部分" if item.partial else "-",
                ]
                for item in result.dirs[:30]
            ],
        ),
        "",
        "## 限制",
        "",
    ]
    lines.extend(f"- {item}" for item in result.limitations)
    return "\n".join(lines)


def cmd_top(args: argparse.Namespace) -> int:
    storage = _open_storage(args)
    run_id = _resolve_run(storage, args.run)
    rows = storage.get_dirs(run_id, limit=5000)
    if args.prefix:
        prefix = normalize(args.prefix)
        rows = [
            row for row in rows if row["path"] == prefix or row["path"].startswith(prefix + "/")
        ]
    rows = rows[: max(1, args.limit)]
    if args.json:
        _print_json(rows)
    else:
        print(
            md_table(
                ["路径", "大小", "文件数", "子目录", "标记"],
                [
                    [
                        row["path"],
                        human_bytes(row["total_bytes"]),
                        row["file_count"],
                        row["dir_count"],
                        ",".join(
                            filter(
                                None,
                                [
                                    "保护" if row["protected"] else "",
                                    "部分" if row["partial"] else "",
                                ],
                            )
                        )
                        or "-",
                    ]
                    for row in rows
                ],
            )
        )
    storage.close()
    return 0


def cmd_inspect(args: argparse.Namespace) -> int:
    guard = PathGuard()
    entries = inspect_path(
        guard,
        args.path,
        depth=max(0, min(3, args.depth)),
        limit=max(1, args.limit),
        time_budget=args.time_budget,
    )
    if args.json:
        _print_json([entry.__dict__ for entry in entries])
        return 0
    print(
        md_table(
            ["路径", "类型", "大小", "文件数", "修改时间", "标记"],
            [
                [
                    entry.path,
                    "目录" if entry.is_dir else "文件",
                    human_bytes(entry.size),
                    entry.file_count,
                    iso_from_ts(entry.mtime) or "-",
                    "保护" if entry.protected else "-",
                ]
                for entry in entries
            ],
        )
    )
    return 0


def cmd_large(args: argparse.Namespace) -> int:
    guard = PathGuard()
    files = find_large_files(
        guard,
        args.root,
        min_size=parse_size(args.min_size),
        limit=max(1, args.limit),
        depth=args.depth,
        time_budget=args.time_budget,
    )
    if args.json:
        _print_json([item.__dict__ for item in files])
        return 0
    print(
        md_table(
            ["路径", "大小", "类型", "修改时间"],
            [
                [item.path, human_bytes(item.size), item.category, iso_from_ts(item.mtime) or "-"]
                for item in files
            ],
        )
    )
    return 0


def cmd_snapshot(args: argparse.Namespace) -> int:
    storage = _open_storage(args)
    if args.snapshot_command == "list":
        rows = storage.list_runs(args.limit)
        if args.json:
            _print_json(rows)
        else:
            print(
                md_table(
                    ["ID", "根", "开始", "条目", "状态", "截断"],
                    [
                        [
                            row["id"],
                            row["root"],
                            row["started_at"],
                            row["entries_visited"],
                            row["status"],
                            row["truncated_reason"] or "-",
                        ]
                        for row in rows
                    ],
                )
            )
    elif args.snapshot_command == "show":
        run_id = _resolve_run(storage, args.run)
        payload = render_json(storage, run_id)
        if args.json:
            _print_json(payload)
        else:
            print(render_markdown(storage, run_id))
    elif args.snapshot_command == "compare":
        current_id = _resolve_run(storage, args.current)
        baseline_id = _resolve_run(storage, args.baseline)
        data = compare_runs(storage, current_id, baseline_id, limit=args.limit)
        if args.json:
            _print_json(data)
        else:
            print(render_compare_markdown(data))
    storage.close()
    return 0


def cmd_anomaly(args: argparse.Namespace) -> int:
    storage = _open_storage(args)
    run_id = _resolve_run(storage, args.run)
    baseline_id = None
    if args.baseline and args.baseline != "previous":
        baseline_id = _resolve_run(storage, args.baseline)
    ruleset = _load_rules(args, PathGuard())
    thresholds = _thresholds_from_args(args, ruleset)
    anomalies = detect(storage, run_id, baseline_run_id=baseline_id, thresholds=thresholds)
    storage.save_anomalies(run_id, anomalies)
    storage.close()
    if args.json:
        _print_json([to_dict(item) for item in anomalies[: args.limit]])
        return 0
    if not anomalies:
        print("未发现超过当前阈值的异常。")
        return 0
    print(
        md_table(
            ["级别", "类型", "路径", "说明"],
            [
                [item.severity, item.kind, item.path, item.detail]
                for item in anomalies[: args.limit]
            ],
        )
    )
    return 0


def cmd_rules(args: argparse.Namespace) -> int:
    guard = PathGuard()
    try:
        ruleset = load_config(args.config, guard)
    except RuleError as exc:
        if args.json:
            _print_json({"ok": False, "errors": exc.errors})
        else:
            print("规则校验失败：", file=sys.stderr)
            for item in exc.errors:
                print(f"- {item}", file=sys.stderr)
        return 2
    if args.rules_command == "validate":
        if args.json:
            _print_json(
                {
                    "ok": True,
                    "version": ruleset.version_hash(),
                    "warnings": ruleset.warnings,
                    "rules": len(ruleset.rules),
                }
            )
        else:
            print(f"规则校验通过：{len(ruleset.rules)} 条，版本 {ruleset.version_hash()}")
            for warning in ruleset.warnings:
                print(f"警告: {warning}")
        return 0
    if args.json:
        _print_json(ruleset.summary())
    else:
        print(
            md_table(
                ["ID", "启用", "根", "风险", "频率"],
                [
                    [rule.id, "是" if rule.enabled else "否", rule.root, rule.risk, rule.frequency]
                    for rule in ruleset.rules
                ],
            )
        )
    return 0


def cmd_candidates(args: argparse.Namespace) -> int:
    guard = PathGuard()
    ruleset = load_config(args.config, guard)
    rule = ruleset.rule(args.rule)
    if rule is None:
        raise ValueError(f"规则不存在: {args.rule}")
    result = collect_candidates(
        rule,
        guard,
        max_entries=args.max_entries,
        time_budget=args.time_budget,
    )
    if args.json:
        _print_json(
            {
                "rule": rule.id,
                "enabled": rule.enabled,
                "scanned_files": result.scanned_files,
                "matched_files": result.matched_files,
                "kept_by_retention": result.kept_by_retention,
                "truncated": result.truncated,
                "truncated_reason": result.truncated_reason,
                "total_bytes": result.total_bytes,
                "candidates": [
                    candidates_to_dict(item) for item in result.candidates[: args.limit]
                ],
                "skipped": result.skipped,
            }
        )
        return 0
    print(f"规则: {rule.id}（{'启用' if rule.enabled else '禁用'}），根: {rule.root}")
    print(
        f"扫描 {result.scanned_files} 文件，命中 {result.matched_files}，"
        f"候选 {len(result.candidates)}（{human_bytes(result.total_bytes)}），"
        f"保留策略排除 {result.kept_by_retention}"
    )
    if result.truncated:
        print(f"截断: {result.truncated_reason}")
    print(
        md_table(
            ["路径", "大小", "修改时间", "类型", "风险"],
            [
                [
                    item.path,
                    human_bytes(item.size),
                    iso_from_ts(item.mtime) or "-",
                    item.category,
                    item.risk,
                ]
                for item in result.candidates[: args.limit]
            ],
        )
    )
    if result.skipped:
        print("\n跳过（前 20 条）：")
        for item in result.skipped[:20]:
            print(f"- {item['path']}: {item['reason']}")
    print("\nDry-run：未删除任何文件。")
    return 0


def cmd_preview(args: argparse.Namespace) -> int:
    guard = PathGuard()
    ruleset = load_config(args.config, guard)
    storage = _open_storage(args)
    plan, results = build_plan(
        ruleset,
        args.rule,
        guard,
        storage,
        max_entries=args.max_entries,
        time_budget=args.time_budget,
        note=args.note or "Dry-run：仅生成计划，未触碰任何文件",
    )
    plan_markdown = render_plan_markdown(plan)
    if args.out:
        _write_text(args.out, plan_markdown)
    if args.json:
        stored = storage.get_plan(plan.plan_id)
        _print_json(stored)
    else:
        print(plan_markdown)
    for result in results:
        if result.truncated:
            print(
                f"警告: 规则 {result.rule.id} 结果被截断：{result.truncated_reason}",
                file=sys.stderr,
            )
    storage.close()
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    storage = _open_storage(args)
    run_id = _resolve_run(storage, args.run)
    if args.ai:
        text = render_ai_summary(storage, run_id, redact=True)
    elif args.format == "json":
        text = dumps(render_json(storage, run_id))
    else:
        text = render_markdown(storage, run_id)
    if args.out:
        _write_text(args.out, text)
    else:
        print(text)
    storage.close()
    return 0


def cmd_mcp(args: argparse.Namespace) -> int:
    storage = _open_storage(args)
    server = McpServer(
        storage,
        config_path=args.config,
        allowed_roots=tuple(args.allowed_root) if args.allowed_root else DEFAULT_ALLOWED_ROOTS,
        max_calls=args.max_calls,
        call_seconds=args.call_seconds,
    )
    print(
        f"disksentry MCP 已启动（只读，stdio）：db={storage.db_path}，"
        f"allowed={','.join(server.allowed_roots)}",
        file=sys.stderr,
    )
    try:
        server.serve()
    finally:
        storage.close()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            return cmd_init(args)
        if args.command == "disk":
            return cmd_disk(args)
        if args.command == "scan":
            return cmd_scan(args)
        if args.command == "top":
            return cmd_top(args)
        if args.command == "inspect":
            return cmd_inspect(args)
        if args.command == "large":
            return cmd_large(args)
        if args.command == "snapshot":
            return cmd_snapshot(args)
        if args.command == "anomaly":
            return cmd_anomaly(args)
        if args.command == "rules":
            return cmd_rules(args)
        if args.command == "candidates":
            return cmd_candidates(args)
        if args.command == "preview":
            return cmd_preview(args)
        if args.command == "report":
            return cmd_report(args)
        if args.command == "mcp":
            return cmd_mcp(args)
    except (PathError, ScannerError, RuleError, ValueError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("已取消", file=sys.stderr)
        return 130
    parser.error("未知命令")
    return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
