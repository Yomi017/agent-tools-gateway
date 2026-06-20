from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

from toolhub.tools.windesktop.retention import RetentionPolicy, cleanup_screenshots


NOW = datetime(2026, 6, 19, 12, 0, tzinfo=UTC)


def _write_png(path: Path, *, age_days: int, size: int = 8) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    timestamp = (NOW - timedelta(days=age_days)).timestamp()
    os.utime(path, (timestamp, timestamp))
    return path


def test_retention_dry_run_does_not_delete_files(tmp_path: Path) -> None:
    output_root = tmp_path / "toolhub-output"
    old_file = _write_png(output_root / "old.png", age_days=45)

    payload = cleanup_screenshots(
        [output_root],
        policy=RetentionPolicy(keep_days=14, keep_count=0),
        apply=False,
        now=NOW,
    )

    assert payload["ok"] is True
    assert payload["totals"]["planned_delete_count"] == 1
    assert payload["totals"]["deleted_count"] == 0
    assert old_file.exists()


def test_retention_applies_to_toolhub_and_bridge_roots(tmp_path: Path) -> None:
    output_root = tmp_path / "toolhub-output"
    bridge_root = tmp_path / "bridge-output"
    old_output = _write_png(output_root / "old-output.png", age_days=30, size=4)
    old_bridge = _write_png(bridge_root / "old-bridge.png", age_days=31, size=5)
    recent_output = _write_png(output_root / "recent-output.png", age_days=3)

    payload = cleanup_screenshots(
        [output_root, bridge_root],
        policy=RetentionPolicy(keep_days=14, keep_count=0),
        apply=True,
        now=NOW,
    )

    assert payload["ok"] is True
    assert payload["totals"]["deleted_count"] == 2
    assert payload["totals"]["deleted_bytes"] == 9
    assert not old_output.exists()
    assert not old_bridge.exists()
    assert recent_output.exists()


def test_retention_keeps_recent_count_even_when_files_are_old(tmp_path: Path) -> None:
    output_root = tmp_path / "toolhub-output"
    oldest = _write_png(output_root / "oldest.png", age_days=90)
    protected_by_count = [
        _write_png(output_root / f"old-{index}.png", age_days=30 + index)
        for index in range(3)
    ]

    payload = cleanup_screenshots(
        [output_root],
        policy=RetentionPolicy(keep_days=14, keep_count=3),
        apply=True,
        now=NOW,
    )

    assert payload["totals"]["deleted_count"] == 1
    assert not oldest.exists()
    assert all(path.exists() for path in protected_by_count)


def test_retention_skips_keep_name_archive_and_symlink(tmp_path: Path) -> None:
    output_root = tmp_path / "toolhub-output"
    old_normal = _write_png(output_root / "old-normal.png", age_days=40)
    keep_name = _write_png(output_root / "keep-old.png", age_days=40)
    archive_file = _write_png(output_root / "archive" / "old-archive.png", age_days=40)
    target = _write_png(tmp_path / "outside.png", age_days=40)
    symlink = output_root / "old-link.png"
    symlink.parent.mkdir(parents=True, exist_ok=True)
    symlink.symlink_to(target)

    payload = cleanup_screenshots(
        [output_root],
        policy=RetentionPolicy(keep_days=14, keep_count=0),
        apply=True,
        now=NOW,
    )

    root_report = payload["roots"][0]
    assert payload["totals"]["deleted_count"] == 1
    assert root_report["protected"]["keep_name_count"] == 1
    assert root_report["skipped"]["skipped_archive_dirs"] == 1
    assert root_report["skipped"]["skipped_symlink_files"] == 1
    assert not old_normal.exists()
    assert keep_name.exists()
    assert archive_file.exists()
    assert symlink.exists()
    assert target.exists()


def test_retention_deduplicates_roots(tmp_path: Path) -> None:
    output_root = tmp_path / "toolhub-output"
    old_file = _write_png(output_root / "old.png", age_days=45)

    payload = cleanup_screenshots(
        [output_root, output_root],
        policy=RetentionPolicy(keep_days=14, keep_count=0),
        apply=True,
        now=NOW,
    )

    assert payload["totals"]["deleted_count"] == 1
    assert len(payload["roots"]) == 1
    assert not old_file.exists()
