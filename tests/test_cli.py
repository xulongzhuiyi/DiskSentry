from __future__ import annotations

import json

from disksentry.cli import main
from disksentry.rules import default_config_path


def test_cli_scan_no_save_json(tree, tmp_path, capsys):
    code = main(
        [
            "--db",
            str(tmp_path / "x.db"),
            "--quiet",
            "scan",
            "--root",
            str(tree),
            "--no-save",
            "--json",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["root"]
    assert payload["truncated"] is False
    assert payload["categories"]


def test_cli_scan_save_and_query(tree, tmp_path, capsys):
    db = str(tmp_path / "test.db")
    assert main(["--db", db, "--quiet", "scan", "--root", str(tree), "--depth", "3", "--json"]) == 0
    capsys.readouterr()

    assert main(["--db", db, "top", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert rows and rows[0]["path"]

    assert main(["--db", db, "snapshot", "list", "--json"]) == 0
    runs = json.loads(capsys.readouterr().out)
    assert len(runs) == 1

    assert main(["--db", db, "report", "--format", "json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["run"]["id"] == runs[0]["id"]

    assert main(["--db", db, "anomaly", "--json"]) == 0
    json.loads(capsys.readouterr().out)


def test_cli_disk_and_inspect(tree, tmp_path, capsys):
    assert main(["--db", str(tmp_path / "x.db"), "disk", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert rows and "mountpoint" in rows[0]

    assert main(["--db", str(tmp_path / "x.db"), "inspect", str(tree), "--json"]) == 0
    entries = json.loads(capsys.readouterr().out)
    assert entries and entries[0]["path"]


def test_cli_rules_validate(capsys):
    assert main(["--config", default_config_path(), "rules", "validate"]) == 0
    assert "规则校验通过" in capsys.readouterr().out


def test_cli_unknown_run_returns_error(tmp_path, capsys):
    assert main(["--db", str(tmp_path / "x.db"), "top", "--run", "999", "--json"]) == 2
    assert "ERROR" in capsys.readouterr().err


def test_threshold_flags_parse():
    from disksentry.cli import _build_parser, _thresholds_from_args

    args = _build_parser().parse_args(
        ["scan", "--disk-warn-pct", "75", "--dir-growth-pct", "10", "--new-dir-min-bytes", "123"]
    )
    thresholds = _thresholds_from_args(args, None)
    assert thresholds.disk_warn_pct == 75
    assert thresholds.dir_growth_pct == 10
    assert thresholds.new_dir_min_bytes == 123
