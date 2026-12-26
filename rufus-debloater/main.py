#!/usr/bin/env python3
"""
Rufus Debloater — Windows 10/11 debloating tool.

Entry point. Run with:
    python main.py              # native Tkinter desktop app
    python main.py --dry-run    # preview only, no system changes
    python main.py --tui        # full-screen terminal dashboard

See README.md for the full feature list and safety notes.
"""

from __future__ import annotations

import argparse
import sys

from colorama import Fore, Style, init as colorama_init

from core.system import RunContext, is_admin, require_windows
from ui.banner import show as show_banner
from features.catalog import FEATURES


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Rufus Debloater")
    p.add_argument("--dry-run", action="store_true", help="Preview changes, apply nothing.")
    p.add_argument("--no-anim", action="store_true", help="Skip the classic menu banner animation.")
    p.add_argument("--list", action="store_true", help="Print the full feature catalog and exit.")
    interface = p.add_mutually_exclusive_group()
    interface.add_argument("--classic-menu", action="store_true",
                           help="Use the older input()-based terminal menu.")
    interface.add_argument("--gui", action="store_true",
                           help="Use the native desktop GUI instead of the terminal dashboard.")
    interface.add_argument("--tui", action="store_true",
                           help="Explicitly use the default full-screen terminal dashboard.")
    return p.parse_args()


def print_catalog() -> None:
    for f in FEATURES:
        print(f"{f.id:<45} [{f.category:<7}] {f.name}")
    print(f"\nTotal features: {len(FEATURES)}")


def main() -> int:
    colorama_init(autoreset=True)
    args = parse_args()

    if args.list:
        print_catalog()
        return 0

    if args.classic_menu:
        show_banner(animate=not args.no_anim)
    require_windows()

    if (args.classic_menu or args.gui) and not is_admin():
        print(Fore.YELLOW + "Not running as Administrator — most changes will fail to apply. "
                             "Re-launch an elevated terminal for live mode." + Style.RESET_ALL)
        print()

    ctx = RunContext(dry_run=args.dry_run, verbose=False)
    try:
        if args.classic_menu:
            from ui.menu import main_menu
            main_menu(ctx)
        elif args.tui:
            from ui.tui import run as run_tui
            run_tui(ctx)
        else:
            from ui.gui import run as run_gui
            run_gui(ctx)
    except KeyboardInterrupt:
        print(Fore.CYAN + "\nInterrupted. No further changes made." + Style.RESET_ALL)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
