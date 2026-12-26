"""
core/revert.py — restore registry values and service start-types from the
backup journals written by core/system.py during `apply`.

Usage:
    python -m core.revert --list
    python -m core.revert --restore-all
    python -m core.revert --restore-last N
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from core.system import (
    RunContext, BACKUP_DIR, IS_WINDOWS,
    _split_path, _TYPE_MAP, SystemActionError,
)

if IS_WINDOWS:
    import winreg  # type: ignore


REG_BACKUP_FILE = BACKUP_DIR / "registry_backup.jsonl"
SVC_BACKUP_FILE = BACKUP_DIR / "services_backup.jsonl"


def _read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    records = []
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    return records


def list_backups() -> None:
    reg_records = _read_jsonl(REG_BACKUP_FILE)
    svc_records = _read_jsonl(SVC_BACKUP_FILE)
    print(f"Registry value backups: {len(reg_records)}")
    for r in reg_records[-20:]:
        print(f"  {r['path']}\\{r['name']}  ->  previously: {r['prev_value']!r}")
    print(f"\nService start-type backups: {len(svc_records)}")
    for r in svc_records[-20:]:
        print(f"  {r['service']}  ->  previously: {r['prev_start_type']!r}")


def _restore_reg_record(ctx: RunContext, record: dict) -> None:
    full_path, name, prev = record["path"], record["name"], record["prev_value"]
    if ctx.dry_run:
        ctx.log(f"[DRY-RUN] would restore {full_path}\\{name} -> {prev!r}")
        return
    if not IS_WINDOWS:
        raise SystemActionError("Registry restore requires Windows.")

    hive, sub = _split_path(full_path)
    if prev is None:
        # Value didn't exist before — delete it if present now.
        try:
            with winreg.OpenKey(hive, sub, 0, winreg.KEY_WRITE) as key:
                winreg.DeleteValue(key, name)
        except FileNotFoundError:
            pass
        ctx.log(f"RESTORE {full_path}\\{name} -> (absent)")
        return

    vtype = winreg.REG_SZ if isinstance(prev, str) else winreg.REG_DWORD
    with winreg.CreateKeyEx(hive, sub, 0, winreg.KEY_WRITE) as key:
        winreg.SetValueEx(key, name, 0, vtype, prev)
    ctx.log(f"RESTORE {full_path}\\{name} -> {prev!r}")


def _restore_svc_record(ctx: RunContext, record: dict) -> None:
    from core.system import service_set_start_type
    service = record["service"]
    prev = record["prev_start_type"]
    if not prev:
        ctx.log(f"SKIP service restore for {service}: no previous state recorded")
        return
    # prev looks like "START_TYPE         : 3   DEMAND_START"; map back to sc config word.
    mapping = {"DEMAND_START": "demand", "AUTO_START": "auto", "DISABLED": "disabled"}
    for key_word, sc_word in mapping.items():
        if key_word in prev:
            service_set_start_type(ctx, service, sc_word)
            return
    ctx.log(f"SKIP service restore for {service}: could not parse {prev!r}")


def restore_all(ctx: RunContext) -> None:
    for r in _read_jsonl(REG_BACKUP_FILE):
        _restore_reg_record(ctx, r)
    for r in _read_jsonl(SVC_BACKUP_FILE):
        _restore_svc_record(ctx, r)


def main() -> None:
    parser = argparse.ArgumentParser(description="Restore Rufus Debloater backups.")
    parser.add_argument("--list", action="store_true", help="List recorded backups.")
    parser.add_argument("--restore-all", action="store_true", help="Restore every recorded value.")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be restored without doing it.")
    args = parser.parse_args()

    ctx = RunContext(dry_run=args.dry_run, verbose=True)

    if args.list:
        list_backups()
    elif args.restore_all:
        restore_all(ctx)
        print(f"Restore pass complete. Log: {ctx.log_path}")
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
