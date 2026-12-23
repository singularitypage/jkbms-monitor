"""Standalone tiny updater for JK BMS Monitor's one-folder Windows build.

The running application copies this EXE to %TEMP% and launches it with the
PID of the app, the verified staging folder and the install folder. We wait
until the app exits so its EXE/DLL files are unlocked, back up the old files,
overlay the new release and restart the app. Standard library only.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import shutil
import subprocess
import sys
import time
import traceback
import uuid
from datetime import datetime
from pathlib import Path


def _local_app_data() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))


def _log(log_file: str | Path | None, text: str) -> None:
    line = f"{datetime.now().isoformat(timespec='seconds')} {text}"
    if log_file:
        try:
            p = Path(log_file)
            p.parent.mkdir(parents=True, exist_ok=True)
            with p.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        except Exception:
            pass


def _message_box(text: str) -> None:
    if os.name == "nt":
        try:
            ctypes.windll.user32.MessageBoxW(None, text, "JK BMS Monitor — обновление", 0x10)
        except Exception:
            pass


def wait_for_process_exit(pid: int, timeout_seconds: float = 40.0) -> bool:
    """Wait for a Windows process to exit. Returns True if it is gone."""
    if pid <= 0:
        return True
    if os.name == "nt":
        synchronize = 0x00100000
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(synchronize, False, int(pid))
        if not handle:
            return True  # already gone (or inaccessible: let the copy report any lock error)
        try:
            result = kernel32.WaitForSingleObject(handle, int(timeout_seconds * 1000))
            return result == 0
        finally:
            kernel32.CloseHandle(handle)
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except OSError:
            return True
        time.sleep(0.1)
    return False


def apply_update(source: str | Path, target: str | Path, exe_name: str = "JkBmsMonitor.exe",
                 backups_root: str | Path | None = None) -> Path:
    """Overlay a verified staging folder onto target, with rollback on error.

    Caller must ensure the process using target has exited. Returns backup dir.
    """
    source = Path(source).resolve()
    target = Path(target).resolve()
    if not source.is_dir():
        raise FileNotFoundError(f"Staging folder does not exist: {source}")
    if not target.is_dir():
        raise FileNotFoundError(f"Target install folder does not exist: {target}")
    if source == target or target in source.parents or source in target.parents:
        raise ValueError("Source and target update folders must not overlap")
    if not (source / exe_name).is_file() or not (source / "_internal").is_dir():
        raise ValueError("Staging folder is not a JK BMS Monitor one-folder build")
    if not (target / exe_name).is_file():
        raise ValueError("Target folder does not contain JkBmsMonitor.exe")

    root = Path(backups_root) if backups_root else _local_app_data() / "JKBmsMonitor" / "backups"
    root.mkdir(parents=True, exist_ok=True)
    backup_dir = root / f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    shutil.copytree(target, backup_dir, ignore=shutil.ignore_patterns("*.log", "*.tmp"))
    try:
        shutil.copytree(source, target, dirs_exist_ok=True)
    except Exception as original:
        # Roll back atomically-ish: replace target with the snapshot taken above.
        try:
            for child in target.iterdir():
                if child.is_dir() and not child.is_symlink():
                    shutil.rmtree(child)
                else:
                    child.unlink()
            shutil.copytree(backup_dir, target, dirs_exist_ok=True)
        except Exception as rollback_exc:
            raise RuntimeError(f"Update failed: {original!r}; rollback failed: {rollback_exc!r}") from original
        raise
    return backup_dir


def prune_backups(backups_root: str | Path, keep: int = 3) -> None:
    root = Path(backups_root)
    if not root.is_dir():
        return
    dirs = sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in dirs[keep:]:
        shutil.rmtree(old, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="JkBmsUpdater")
    parser.add_argument("--pid", type=int, default=0)
    parser.add_argument("--source", required=True)
    parser.add_argument("--target", required=True)
    parser.add_argument("--exe", default="JkBmsMonitor.exe")
    parser.add_argument("--version", default="")
    parser.add_argument("--from-version", default="")
    parser.add_argument("--wait", type=float, default=40.0)
    parser.add_argument("--backup-root", default="", help="optional override of the backup directory")
    parser.add_argument("--log", default=str(_local_app_data() / "JKBmsMonitor" / "updater.log"))
    parser.add_argument("--no-restart", action="store_true", help="for updater self-tests only")
    args = parser.parse_args(argv)

    try:
        _log(args.log, f"OTA {args.from_version} -> {args.version}: waiting for PID {args.pid}")
        if not wait_for_process_exit(args.pid, args.wait):
            raise TimeoutError("Приложение не завершило работу за отведённое время")
        _log(args.log, f"Applying {args.source} -> {args.target}")
        backup = apply_update(args.source, args.target, args.exe,
                              backups_root=(args.backup_root or None))
        _log(args.log, f"Files replaced. Backup: {backup}")
        try:
            (Path(args.target) / ".ota-version").write_text(json.dumps({
                "version": args.version,
                "installed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                "backup": str(backup),
            }, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass
        prune_backups(backup.parent, keep=3)
        if not args.no_restart:
            exe_path = Path(args.target).resolve() / args.exe
            flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            subprocess.Popen([str(exe_path)], cwd=str(Path(args.target).resolve()), close_fds=True,
                             creationflags=flags)
            _log(args.log, f"Restarted: {exe_path}")
        # staging is no longer needed after a successful copy
        try:
            shutil.rmtree(args.source)
        except Exception:
            pass
        if not args.no_restart:
            _log(args.log, "Update complete")
        return 0
    except Exception as exc:
        _log(args.log, "ERROR: " + traceback.format_exc().replace("\n", " | "))
        if not args.no_restart:
            _message_box("Не удалось установить обновление JK BMS Monitor.\n" + str(exc) +
                         "\n\nПодробности: " + str(args.log) + "\nСкачайте свежий архив вручную со страницы Releases.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
