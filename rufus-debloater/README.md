# Rufus Debloater

Windows 10/11 debloating tool with a native Tkinter desktop app. 100+
individually toggleable, documented, mostly-reversible tweaks across
bloatware removal, telemetry, services, startup, UI and performance.

## Install

```bash
pip install -r requirements.txt
```

Python 3.10+. Live system changes only run on Windows 10/11; on any other OS
the tool runs in inspect mode (banner + catalog browsing work, `--dry-run`
is forced).

## Run

```bash
python main.py                 # native desktop app
python main.py --dry-run       # preview every change, nothing is applied
python main.py --list          # print the full catalog (all feature IDs) and exit
python main.py --tui           # full-screen terminal dashboard
python main.py --classic-menu  # older input()-based text menu
```

Launch from an **elevated** (Administrator) terminal for live mode. Running
unelevated is fine for `--dry-run` and browsing.

## Desktop app

The default app is a native Tkinter interface (`ui/gui.py`) with an overview
dashboard and sidebar navigation for exploring tweaks, managing the selection,
reviewing restore points, and checking session activity. Search the catalog,
inspect each feature's risk and reversibility, and confirm before applying or
restoring. Preview mode is available with `--dry-run`.

## Other interfaces

Launch with `python main.py --tui` for the terminal dashboard, or
`python main.py --classic-menu` for the older input-based menu.

State logic (cursor movement, toggling, the apply pipeline) is pure and unit
tested without needing a real terminal — see `tests/test_tui_state.py`:

```bash
python tests/test_tui_state.py
```

## How it works

- `features/catalog.py` — the single source of truth. Every feature is a
  `Feature(id, name, category, description, risk, reversible, apply, revert)`.
  Nothing in here is a stub; every `apply` calls into `core/system.py`.
- `core/system.py` — the only module that touches the registry
  (`winreg`), services (`sc.exe`), or AppX packages (`Remove-AppxPackage`
  via PowerShell). Every mutation is backed up first.
- Backups land in `backups/registry_backup.jsonl` and
  `backups/services_backup.jsonl` — one JSON line per change, with the
  previous value captured before the write.
- `core/revert.py` reads those journals back and restores previous values:

  ```bash
  python -m core.revert --list          # show what's backed up
  python -m core.revert --restore-all --dry-run   # preview a full revert
  python -m core.revert --restore-all             # actually revert
  ```

- Logs of every session land in `logs/run_<timestamp>.log`.

## Categories (feature count may grow — `--list` always has the live count)

| Category | What it covers |
|---|---|
| `BLOAT`   | Per-app AppX/UWP removal (Xbox apps, Bing apps, OEM extras, preinstalled 3rd-party apps like Spotify/TikTok/Candy Crush) |
| `PRIVACY` | Telemetry level, advertising ID, activity feed, Cortana policy, feedback frequency, diagnostic data |
| `SVC`     | Non-critical services (DiagTrack, SysMain, WSearch, Xbox services, etc.) set to disabled, with previous start-type recorded |
| `STARTUP` | Known bloat autostart entries removed from the per-user `Run` key |
| `UI`      | Explorer/taskbar/Start menu visual tweaks |
| `NET`     | Delivery Optimization peer-sharing, legacy NetBIOS/LLTD, Wi-Fi Sense |
| `PERF`    | Visual effects, GPU/power scheduling, Game DVR, background apps, and 45 optional startup controls |

The 50 additional performance entries include five advanced system-wide
settings (power throttling, GPU scheduling, network throttling, background
apps, and Game DVR) plus 45 optional current-user startup controls. The
system-wide settings may need a reboot and can affect heat, battery life,
notifications, or gaming features; they are marked moderate risk. Startup
controls only remove a matching `Run` value, do not uninstall apps, and
report missing entries as no-ops. All 50 require explicit selection and are
excluded from "select all safe."

## What this tool deliberately will NOT do

No feature here disables Windows Defender/Microsoft Defender Antivirus,
tampers with Windows Update's ability to install *security* updates, deletes
system files directly, or modifies security policy (UAC level, SmartScreen,
BitLocker, Secure Boot, firewall). Those are the kinds of "debloat" tweaks
that break machines or quietly remove protection — this tool trades raw
feature count for every single entry being something you could explain and
undo. AppX removals are reinstallable from the Microsoft Store; registry and
service tweaks are restorable with `core.revert`.

## Project layout

```
rufus-debloater/
├── main.py                 entry point
├── requirements.txt
├── core/
│   ├── system.py           registry / service / appx primitives + backup
│   └── revert.py           restore tool
├── features/
│   └── catalog.py          the 100+ feature definitions
├── ui/
│   ├── tui.py              full-screen terminal dashboard
│   ├── gui.py              native Tkinter desktop interface
│   ├── banner.py           rainbow ASCII banner + animation
│   └── menu.py             interactive terminal menu
├── backups/                 JSONL backup journals (created at runtime)
└── logs/                    per-run logs (created at runtime)
```
