from __future__ import annotations

import argparse
import json
import os
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Iterable

from ...config import load_settings


DEFAULT_KEEP_DAYS = 14
DEFAULT_KEEP_COUNT = 200
MAX_LISTED_FILES = 200


@dataclass(frozen=True)
class ScreenshotFile:
    path: Path
    root: Path
    mtime: datetime
    size_bytes: int

    @property
    def relative_path(self) -> str:
        try:
            return self.path.relative_to(self.root).as_posix()
        except ValueError:
            return self.path.name


@dataclass(frozen=True)
class RetentionPolicy:
    keep_days: int = DEFAULT_KEEP_DAYS
    keep_count: int = DEFAULT_KEEP_COUNT

    def __post_init__(self) -> None:
        if self.keep_days < 0:
            raise ValueError("keep_days must be greater than or equal to 0")
        if self.keep_count < 0:
            raise ValueError("keep_count must be greater than or equal to 0")


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _normalize_roots(roots: Iterable[Path]) -> list[Path]:
    normalized: list[Path] = []
    seen: set[Path] = set()
    for root in roots:
        resolved = root.expanduser().resolve(strict=False)
        if resolved in seen:
            continue
        seen.add(resolved)
        normalized.append(resolved)
    return normalized


def _is_keep_filename(path: Path) -> bool:
    return "keep-" in path.name


def _is_regular_png(path: Path) -> bool:
    return path.suffix.lower() == ".png" and path.is_file() and not path.is_symlink()


def _scan_root(root: Path) -> tuple[list[ScreenshotFile], dict[str, int]]:
    files: list[ScreenshotFile] = []
    counters = {
        "skipped_archive_dirs": 0,
        "skipped_symlink_dirs": 0,
        "skipped_symlink_files": 0,
        "skipped_non_png_files": 0,
    }
    if not root.exists():
        return files, counters

    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        current_dir = Path(dirpath)
        kept_dirnames: list[str] = []
        for dirname in dirnames:
            child = current_dir / dirname
            if dirname.lower() == "archive":
                counters["skipped_archive_dirs"] += 1
                continue
            if child.is_symlink():
                counters["skipped_symlink_dirs"] += 1
                continue
            kept_dirnames.append(dirname)
        dirnames[:] = kept_dirnames

        for filename in filenames:
            path = current_dir / filename
            if path.is_symlink():
                counters["skipped_symlink_files"] += 1
                continue
            if path.suffix.lower() != ".png":
                counters["skipped_non_png_files"] += 1
                continue
            if not _is_regular_png(path):
                counters["skipped_non_png_files"] += 1
                continue
            stat = path.stat()
            files.append(
                ScreenshotFile(
                    path=path,
                    root=root,
                    mtime=datetime.fromtimestamp(stat.st_mtime, tz=UTC),
                    size_bytes=stat.st_size,
                )
            )
    return files, counters


def _file_payload(item: ScreenshotFile) -> dict[str, Any]:
    return {
        "path": str(item.path),
        "relative_path": item.relative_path,
        "mtime": item.mtime.isoformat(),
        "size_bytes": item.size_bytes,
    }


def plan_root_cleanup(
    root: Path,
    *,
    policy: RetentionPolicy,
    now: datetime | None = None,
) -> dict[str, Any]:
    resolved_root = root.expanduser().resolve(strict=False)
    current_time = now or _utc_now()
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=UTC)
    cutoff = current_time - timedelta(days=policy.keep_days)
    files, counters = _scan_root(resolved_root)

    sorted_files = sorted(files, key=lambda item: (item.mtime, str(item.path)), reverse=True)
    newest_paths = {
        item.path
        for item in sorted_files[: policy.keep_count]
    } if policy.keep_count else set()

    protected_keep_name = 0
    protected_recent = 0
    protected_newest = 0
    planned_delete: list[ScreenshotFile] = []

    for item in sorted_files:
        if _is_keep_filename(item.path):
            protected_keep_name += 1
            continue
        if item.mtime >= cutoff:
            protected_recent += 1
            continue
        if item.path in newest_paths:
            protected_newest += 1
            continue
        planned_delete.append(item)

    reclaimable_bytes = sum(item.size_bytes for item in planned_delete)
    return {
        "root": str(resolved_root),
        "exists": resolved_root.exists(),
        "cutoff": cutoff.isoformat(),
        "scanned_png_count": len(files),
        "planned_delete_count": len(planned_delete),
        "reclaimable_bytes": reclaimable_bytes,
        "protected": {
            "recent_count": protected_recent,
            "newest_count": protected_newest,
            "keep_name_count": protected_keep_name,
        },
        "skipped": counters,
        "planned_delete_files": [_file_payload(item) for item in planned_delete[:MAX_LISTED_FILES]],
        "_planned_delete_paths": [item.path for item in planned_delete],
    }


def cleanup_screenshots(
    roots: Iterable[Path],
    *,
    policy: RetentionPolicy | None = None,
    apply: bool = False,
    now: datetime | None = None,
) -> dict[str, Any]:
    active_policy = policy or RetentionPolicy()
    root_reports: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    deleted_count = 0
    deleted_bytes = 0

    for root in _normalize_roots(roots):
        report = plan_root_cleanup(root, policy=active_policy, now=now)
        planned_paths = list(report.pop("_planned_delete_paths"))
        root_deleted_count = 0
        root_deleted_bytes = 0
        if apply:
            for path in planned_paths:
                try:
                    size = path.stat().st_size
                    path.unlink()
                except FileNotFoundError:
                    continue
                except OSError as exc:
                    errors.append({"path": str(path), "error": str(exc)})
                    continue
                deleted_count += 1
                deleted_bytes += size
                root_deleted_count += 1
                root_deleted_bytes += size
            report["deleted_count"] = root_deleted_count
            report["deleted_bytes"] = root_deleted_bytes
        else:
            report["deleted_count"] = 0
            report["deleted_bytes"] = 0
        root_reports.append(report)

    planned_count = sum(int(root["planned_delete_count"]) for root in root_reports)
    reclaimable_bytes = sum(int(root["reclaimable_bytes"]) for root in root_reports)
    return {
        "ok": not errors,
        "apply": apply,
        "policy": {
            "keep_days": active_policy.keep_days,
            "keep_count": active_policy.keep_count,
        },
        "roots": root_reports,
        "totals": {
            "planned_delete_count": planned_count,
            "reclaimable_bytes": reclaimable_bytes,
            "deleted_count": deleted_count,
            "deleted_bytes": deleted_bytes,
            "error_count": len(errors),
        },
        "errors": errors,
    }


def configured_windesktop_roots() -> list[Path]:
    runtime = load_settings().windesktop()
    return [*runtime.allowed_output_roots, runtime.bridge_output_root]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Clean retained WinDesktop screenshot PNGs from ToolHub and VM shared output roots.",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Delete files. Without this flag the command only prints a dry-run plan.",
    )
    parser.add_argument(
        "--keep-days",
        type=int,
        default=int(os.getenv("WINDESKTOP_RETENTION_DAYS", DEFAULT_KEEP_DAYS)),
        help=f"Keep screenshots modified within this many days. Default: {DEFAULT_KEEP_DAYS}.",
    )
    parser.add_argument(
        "--keep-count",
        type=int,
        default=int(os.getenv("WINDESKTOP_RETENTION_KEEP_COUNT", DEFAULT_KEEP_COUNT)),
        help=f"Keep this many newest screenshots per root. Default: {DEFAULT_KEEP_COUNT}.",
    )
    parser.add_argument(
        "--pretty",
        action="store_true",
        help="Pretty-print JSON output.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        policy = RetentionPolicy(keep_days=args.keep_days, keep_count=args.keep_count)
        payload = cleanup_screenshots(
            configured_windesktop_roots(),
            policy=policy,
            apply=args.apply,
        )
    except Exception as exc:
        payload = {
            "ok": False,
            "error": {
                "type": type(exc).__name__,
                "message": str(exc),
            },
        }
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
        return 1

    print(
        json.dumps(
            payload,
            ensure_ascii=False,
            indent=2 if args.pretty else None,
            sort_keys=True,
        )
    )
    return 0 if payload.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
