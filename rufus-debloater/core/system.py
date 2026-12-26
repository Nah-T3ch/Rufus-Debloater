"""
core/system.py — low-level system interaction layer for Rufus Debloater.

Everything that actually touches the Windows registry, services, or
installed packages goes through this module. This is the ONLY place
that is allowed to call winreg / subprocess for system mutation, which
keeps the rest of the codebase testable and auditable.

Platform: Windows 10/11 only for real mutations. Importable on any OS;
`winreg` is imported lazily so the catalog and UI can be inspected/tested
on non-Windows systems (dry-run mode).
"""

from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

IS_WINDOWS = platform.system() == "Windows"

if IS_WINDOWS:
    import winreg  # type: ignore
else:
    winreg = None  # type: ignore


BACKUP_DIR = Path(__file__).resolve().parent.parent / "backups"
LOG_DIR = Path(__file__).resolve().parent.parent / "logs"
BACKUP_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR.mkdir(parents=True, exist_ok=True)

_HIVE_MAP = {}
if IS_WINDOWS:
    _HIVE_MAP = {
        "HKLM": winreg.HKEY_LOCAL_MACHINE,
        "HKCU": winreg.HKEY_CURRENT_USER,
        "HKCR": winreg.HKEY_CLASSES_ROOT,
        "HKU": winreg.HKEY_USERS,
    }

_TYPE_MAP = {}
if IS_WINDOWS:
    _TYPE_MAP = {
        "REG_SZ": winreg.REG_SZ,
        "REG_DWORD": winreg.REG_DWORD,
        "REG_QWORD": winreg.REG_QWORD,
        "REG_BINARY": winreg.REG_BINARY,
        "REG_EXPAND_SZ": winreg.REG_EXPAND_SZ,
        "REG_MULTI_SZ": winreg.REG_MULTI_SZ,
    }


class SystemActionError(RuntimeError):
    """Raised when a feature action fails to apply or revert cleanly."""


@dataclass
class ActionResult:
    ok: bool
    message: str
    detail: Optional[str] = None
    reverted: bool = False


@dataclass
class RunContext:
    """Carries global run options through every feature call."""
    dry_run: bool = False
    verbose: bool = False
    log_path: Path = field(default_factory=lambda: LOG_DIR / f"run_{int(time.time())}.log")

    def log(self, line: str) -> None:
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        entry = f"[{stamp}] {line}"
        if self.verbose:
            print(entry)
        with open(self.log_path, "a", encoding="utf-8") as fh:
            fh.write(entry + "\n")


# --------------------------------------------------------------------------
# Registry primitives
# --------------------------------------------------------------------------

def _split_path(full_path: str) -> tuple[int, str]:
    """'HKLM\\Software\\...' -> (winreg.HKEY_LOCAL_MACHINE, 'Software\\...')"""
    hive_str, _, rest = full_path.partition("\\")
    if hive_str not in _HIVE_MAP:
        raise SystemActionError(f"Unknown registry hive: {hive_str!r}")
    return _HIVE_MAP[hive_str], rest


def reg_read(full_path: str, name: str) -> Any:
    """Read a value. Returns None if the key/value does not exist."""
    if not IS_WINDOWS:
        return None
    hive, sub = _split_path(full_path)
    try:
        with winreg.OpenKey(hive, sub, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, name)
            return value
    except FileNotFoundError:
        return None


def reg_set(ctx: RunContext, full_path: str, name: str, value: Any, value_type: str = "REG_DWORD") -> ActionResult:
    """
    Set a registry value, creating the key path if needed.
    Automatically backs up the previous value (or 'absent' marker) before writing.
    """
    prev = reg_read(full_path, name)
    _backup_value(full_path, name, prev)

    if ctx.dry_run:
        ctx.log(f"[DRY-RUN] would set {full_path}\\{name} = {value} ({value_type})")
        return ActionResult(True, f"(dry-run) would set {name} = {value}")

    if not IS_WINDOWS:
        raise SystemActionError("Registry writes require Windows.")

    hive, sub = _split_path(full_path)
    try:
        with winreg.CreateKeyEx(hive, sub, 0, winreg.KEY_WRITE) as key:
            winreg.SetValueEx(key, name, 0, _TYPE_MAP[value_type], value)
        ctx.log(f"SET {full_path}\\{name} = {value} ({value_type})")
        return ActionResult(True, f"Set {name} = {value}")
    except OSError as exc:
        raise SystemActionError(f"Failed to set {full_path}\\{name}: {exc}") from exc


def reg_delete(ctx: RunContext, full_path: str, name: str) -> ActionResult:
    prev = reg_read(full_path, name)
    _backup_value(full_path, name, prev)

    if ctx.dry_run:
        ctx.log(f"[DRY-RUN] would delete {full_path}\\{name}")
        return ActionResult(True, "(dry-run) would delete value")

    if not IS_WINDOWS:
        raise SystemActionError("Registry writes require Windows.")

    hive, sub = _split_path(full_path)
    try:
        with winreg.OpenKey(hive, sub, 0, winreg.KEY_WRITE) as key:
            winreg.DeleteValue(key, name)
        ctx.log(f"DELETE {full_path}\\{name}")
        return ActionResult(True, "Deleted value")
    except FileNotFoundError:
        return ActionResult(True, "Value already absent")
    except OSError as exc:
        raise SystemActionError(f"Failed to delete {full_path}\\{name}: {exc}") from exc


def _backup_value(full_path: str, name: str, prev_value: Any) -> None:
    """Append a JSON-lines backup record so reverts are possible later."""
    record = {
        "ts": time.time(),
        "path": full_path,
        "name": name,
        "prev_value": prev_value,
    }
    backup_file = BACKUP_DIR / "registry_backup.jsonl"
    with open(backup_file, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\n")


# --------------------------------------------------------------------------
# Services
# --------------------------------------------------------------------------

def service_set_start_type(ctx: RunContext, service_name: str, start_type: str) -> ActionResult:
    """
    start_type in {"auto", "demand", "disabled", "delayed-auto"}.
    Uses `sc.exe config` — reversible by recording the previous start type.
    """
    valid = {"auto", "demand", "disabled", "delayed-auto"}
    if start_type not in valid:
        raise SystemActionError(f"Invalid start_type {start_type!r}, must be one of {valid}")

    prev = _service_query_start_type(service_name)
    record = {"ts": time.time(), "service": service_name, "prev_start_type": prev}
    with open(BACKUP_DIR / "services_backup.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\n")

    if ctx.dry_run:
        ctx.log(f"[DRY-RUN] would set service {service_name} start={start_type}")
        return ActionResult(True, f"(dry-run) would set {service_name} -> {start_type}")

    if not IS_WINDOWS:
        raise SystemActionError("Service changes require Windows.")

    try:
        subprocess.run(
            ["sc", "config", service_name, f"start={start_type}"],
            check=True, capture_output=True, text=True,
        )
        ctx.log(f"SERVICE {service_name} start={start_type} (was {prev})")
        return ActionResult(True, f"{service_name} -> {start_type}")
    except subprocess.CalledProcessError as exc:
        raise SystemActionError(f"sc config failed for {service_name}: {exc.stderr}") from exc


def _service_query_start_type(service_name: str) -> Optional[str]:
    if not IS_WINDOWS:
        return None
    try:
        out = subprocess.run(
            ["sc", "qc", service_name], check=True, capture_output=True, text=True
        ).stdout
        for line in out.splitlines():
            if "START_TYPE" in line:
                return line.strip()
    except subprocess.CalledProcessError:
        return None
    return None


# --------------------------------------------------------------------------
# AppX / UWP packages
# --------------------------------------------------------------------------

def appx_remove(ctx: RunContext, package_pattern: str, all_users: bool = True) -> ActionResult:
    """
    Remove an AppX package by (wildcard) name, e.g. 'Microsoft.XboxApp*'.
    Logs the exact package names removed so the catalog list is the source
    of truth for what *would* be removed, and this is the executor.
    """
    if ctx.dry_run:
        ctx.log(f"[DRY-RUN] would remove AppX package matching {package_pattern}")
        return ActionResult(True, f"(dry-run) would remove {package_pattern}")

    if not IS_WINDOWS:
        raise SystemActionError("AppX removal requires Windows.")

    scope = "AllUsers" if all_users else "CurrentUser"
    ps_cmd = (
        f"Get-AppxPackage -Name '{package_pattern}' {'-AllUsers' if all_users else ''} | "
        f"Remove-AppxPackage {'-AllUsers' if all_users else ''}"
    )
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_cmd],
            capture_output=True, text=True,
        )
        if proc.returncode != 0 and proc.stderr.strip():
            ctx.log(f"APPX REMOVE WARN {package_pattern}: {proc.stderr.strip()}")
            return ActionResult(False, f"Warning removing {package_pattern}", detail=proc.stderr.strip())
        ctx.log(f"APPX REMOVE {package_pattern} (scope={scope})")
        return ActionResult(True, f"Removed {package_pattern}")
    except OSError as exc:
        raise SystemActionError(f"PowerShell invocation failed: {exc}") from exc


def is_admin() -> bool:
    if not IS_WINDOWS:
        return False
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def require_windows() -> None:
    if not IS_WINDOWS:
        print("This tool performs real system changes only on Windows 10/11.")
        print("Running here in INSPECT / DRY-RUN mode only.\n")
