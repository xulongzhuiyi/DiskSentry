from __future__ import annotations

import os

import pytest

from disksentry.paths import PathError, PathGuard, normalize
from disksentry.sanitize import is_sensitive_name, redact_path


def test_normalize_requires_absolute_path():
    with pytest.raises(PathError):
        normalize("relative/path")
    with pytest.raises(PathError):
        normalize("/bad\x00path")


def test_normalize_collapses_traversal():
    assert normalize("/www/cache/x/../wpcache/f") == "/www/cache/wpcache/f"
    assert normalize("/var//log/") == "/var/log"


def test_wpcache_protected():
    guard = PathGuard()
    assert not guard.check_cleanup("/www/cache/wpcache").allowed
    assert not guard.check_cleanup("/www/cache/wpcache/deep/file").allowed
    assert guard.check_read("/www/cache/wpcache/deep/file").allowed
    assert guard.is_protected("/www/cache/wpcache")


def test_wwwroot_protected():
    guard = PathGuard()
    assert not guard.check_cleanup("/www/wwwroot").allowed
    assert not guard.check_cleanup("/www/wwwroot/site/wp-content/uploads/a.jpg").allowed
    assert not guard.check_bulk_root("/www/wwwroot").allowed
    assert not guard.check_bulk_root("/www/wwwroot/site").allowed
    assert not guard.check_bulk_root("/www/wwwroot/site/wp-content").allowed


def test_broad_roots_rejected():
    guard = PathGuard()
    for path in ("/", "/var", "/var/log", "/tmp", "/www", "/www/cache", "/home"):
        assert not guard.check_bulk_root(path).allowed, path
    assert guard.check_bulk_root("/var/log/nginx").allowed
    assert guard.check_bulk_root("/www/cache/nginx").allowed
    assert guard.check_bulk_root("/tmp/myapp-logs").allowed


def test_protected_ancestor_rejected():
    guard = PathGuard()
    assert not guard.check_bulk_root("/www/cache").allowed
    assert not guard.check_cleanup("/www/cache").allowed
    assert guard.is_ancestor_of_protected("/www/cache")
    assert not guard.is_ancestor_of_protected("/www/cache/wpcache")


def test_directory_not_cleanup_candidate(tmp_path):
    directory = tmp_path / "dir"
    directory.mkdir()
    assert not PathGuard().check_cleanup(str(directory)).allowed


def test_symlink_and_special_files_not_cleanup_candidates(tmp_path):
    target = tmp_path / "target.log"
    target.write_text("x")
    link = tmp_path / "link.log"
    os.symlink(target, link)
    assert not PathGuard().check_cleanup(str(link)).allowed
    fifo = tmp_path / "fifo"
    try:
        os.mkfifo(fifo)
    except OSError:
        pytest.skip("当前平台不支持 mkfifo")
    assert not PathGuard().check_cleanup(str(fifo)).allowed


def test_audit_findings_protected():
    guard = PathGuard()
    for path in (
        "/www/server",
        "/www/server/panel/logs",
        "/www/server/pyporject_evn",
        "/www/server/panel/pyenv_20260817_093958",
        "/var/log/journal",
        "/var/log/atop",
        "/var/cache/apt",
        "/var/backups",
        "/.Recycle_bin",
        "/www/.Recycle_bin",
    ):
        assert not guard.check_bulk_root(path).allowed, path
    assert not guard.check_cleanup("/www/swap").allowed
    assert not guard.check_cleanup("/.Recycle_bin").allowed
    assert guard.check_read("/www/server/panel/data/hids_data").allowed
    assert guard.check_bulk_root("/www/wwwlogs").allowed


def test_sensitive_names_rejected():
    guard = PathGuard()
    for path in (
        "/var/log/nginx/site.key",
        "/var/log/nginx/site.pem",
        "/var/log/nginx/.env",
        "/var/log/nginx/db.sql",
        "/var/log/nginx/backup.tar.bak",
    ):
        assert not guard.check_cleanup(path).allowed, path
    assert guard.check_cleanup("/var/log/nginx/access.log.1.gz").allowed


def test_symlink_escape_to_protected(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "f.log").write_bytes(b"x")
    link = tmp_path / "link"
    os.symlink(outside, link)
    guard = PathGuard(extra_protected=(str(outside),))
    decision = guard.check_cleanup(str(link / "f.log"))
    assert not decision.allowed


def test_mcp_path_allowlist():
    guard = PathGuard()
    assert guard.check_mcp_path("/var/log/nginx", ("/var",)).allowed
    assert not guard.check_mcp_path("/etc/passwd", ("/var",)).allowed
    assert not guard.check_mcp_path("/etc/passwd", ("/etc",)).allowed
    assert not guard.check_mcp_path("/root/.ssh", ("/root",)).allowed
    assert guard.check_mcp_path("/", ("/var",)).allowed


def test_mcp_symlink_escape(tmp_path):
    link = tmp_path / "etc-link"
    os.symlink("/etc", link)
    guard = PathGuard()
    decision = guard.check_mcp_path(str(link), (str(tmp_path),))
    assert not decision.allowed


def test_sensitive_name_detection():
    assert is_sensitive_name("id_rsa")
    assert is_sensitive_name("site.pem")
    assert is_sensitive_name("wp-config.php")
    assert not is_sensitive_name("access.log")
    assert not is_sensitive_name("archive.tar.gz")


def test_redact_path():
    assert redact_path("/home/alice/data/file.txt") == "/home/<user>/data/file.txt"
    assert redact_path("/home/alice/.env") == "/home/<user>/<redacted>"
    assert redact_path("/var/log/nginx/access.log") == "/var/log/nginx/access.log"
