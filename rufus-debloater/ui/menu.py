"""
ui/menu.py — interactive terminal menu for browsing/selecting/applying features.

Pure stdlib + colorama. No curses dependency (keeps it portable across
Windows Terminal, legacy conhost, and ConPTY).
"""

from __future__ import annotations

import sys
from typing import Optional

from colorama import Fore, Style

from core.system import RunContext, SystemActionError
from features.catalog import FEATURES, Feature, get_categories, by_category

CATEGORY_LABELS = {
    "BLOAT": "Bloatware / UWP app removal",
    "PRIVACY": "Privacy & telemetry",
    "SVC": "Services",
    "STARTUP": "Startup entries",
    "UI": "Explorer / visual tweaks",
    "NET": "Network tweaks",
    "PERF": "Performance tweaks",
}

RISK_COLOR = {"safe": Fore.GREEN, "moderate": Fore.YELLOW}


def _header(text: str) -> None:
    print()
    print(Fore.CYAN + Style.BRIGHT + "═" * 78 + Style.RESET_ALL)
    print(Fore.CYAN + Style.BRIGHT + f"  {text}" + Style.RESET_ALL)
    print(Fore.CYAN + Style.BRIGHT + "═" * 78 + Style.RESET_ALL)


def _print_feature_row(idx: int, f: Feature, selected: bool) -> None:
    mark = f"{Fore.GREEN}[x]{Style.RESET_ALL}" if selected else "[ ]"
    risk_color = RISK_COLOR.get(f.risk, Fore.WHITE)
    print(f"  {idx:>3}. {mark} {f.name}  {risk_color}({f.risk}){Style.RESET_ALL}")


def main_menu(ctx: RunContext) -> None:
    selected: set[str] = set()

    while True:
        _header("RUFUS DEBLOATER — MAIN MENU")
        print(f"  Mode: {Fore.YELLOW if ctx.dry_run else Fore.RED}"
              f"{'DRY-RUN (no changes will be made)' if ctx.dry_run else 'LIVE — changes will be applied'}"
              f"{Style.RESET_ALL}")
        print(f"  Selected so far: {Fore.MAGENTA}{len(selected)}{Style.RESET_ALL} feature(s)")
        print()
        cats = get_categories()
        for i, cat in enumerate(cats, start=1):
            count = len(by_category(cat))
            print(f"  {i}. {CATEGORY_LABELS.get(cat, cat):<32} ({count} features)")
        print(f"  {len(cats) + 1}. View / edit current selection ({len(selected)})")
        print(f"  {len(cats) + 2}. Toggle dry-run mode")
        print(f"  {len(cats) + 3}. APPLY selected features")
        print(f"  {len(cats) + 4}. Select ALL safe features")
        print(f"  0. Quit")
        print()

        choice = input(f"{Fore.WHITE}Choose an option: {Style.RESET_ALL}").strip()
        if not choice.isdigit():
            print(Fore.RED + "Enter a number." + Style.RESET_ALL)
            continue
        n = int(choice)

        if n == 0:
            print(Fore.CYAN + "Exiting. Logs saved at: " + str(ctx.log_path) + Style.RESET_ALL)
            return
        elif 1 <= n <= len(cats):
            _category_menu(cats[n - 1], selected)
        elif n == len(cats) + 1:
            _selection_menu(selected)
        elif n == len(cats) + 2:
            ctx.dry_run = not ctx.dry_run
        elif n == len(cats) + 3:
            _apply_selected(ctx, selected)
        elif n == len(cats) + 4:
            for f in FEATURES:
                if f.risk == "safe":
                    selected.add(f.id)
            print(Fore.GREEN + f"Selected {len(selected)} safe features." + Style.RESET_ALL)
        else:
            print(Fore.RED + "Invalid option." + Style.RESET_ALL)


def _category_menu(cat: str, selected: set[str]) -> None:
    feats = by_category(cat)
    while True:
        _header(f"{CATEGORY_LABELS.get(cat, cat)} ({len(feats)} features)")
        for i, f in enumerate(feats, start=1):
            _print_feature_row(i, f, f.id in selected)
        print()
        print("  Enter numbers separated by commas to toggle (e.g. 1,3,5), 'a' for all, 'd' to describe, or 0 to go back.")
        raw = input(f"{Fore.WHITE}> {Style.RESET_ALL}").strip().lower()

        if raw == "0":
            return
        if raw == "a":
            for f in feats:
                selected.add(f.id)
            continue
        if raw.startswith("d"):
            parts = raw[1:].replace(",", " ").split()
            for p in parts:
                if p.isdigit() and 1 <= int(p) <= len(feats):
                    f = feats[int(p) - 1]
                    print(f"\n  {Fore.CYAN}{f.name}{Style.RESET_ALL} [{f.id}]")
                    print(f"  {f.description}")
                    print(f"  Reversible: {'yes' if f.reversible else 'no (re-download/reinstall only)'}\n")
            input("  (press enter to continue)")
            continue

        for tok in raw.replace(",", " ").split():
            if tok.isdigit() and 1 <= int(tok) <= len(feats):
                f = feats[int(tok) - 1]
                if f.id in selected:
                    selected.remove(f.id)
                else:
                    selected.add(f.id)


def _selection_menu(selected: set[str]) -> None:
    _header(f"CURRENT SELECTION ({len(selected)})")
    if not selected:
        print("  Nothing selected yet.")
    else:
        from features.catalog import by_id
        for fid in sorted(selected):
            f = by_id(fid)
            if f:
                print(f"  - {f.name}  [{f.category}]")
    input("\n  (press enter to continue)")


def _apply_selected(ctx: RunContext, selected: set[str]) -> None:
    from features.catalog import by_id

    if not selected:
        print(Fore.YELLOW + "Nothing selected. Pick features from a category first." + Style.RESET_ALL)
        return

    _header(f"APPLY {len(selected)} FEATURE(S)" + (" — DRY RUN" if ctx.dry_run else " — LIVE"))
    if not ctx.dry_run:
        confirm = input(Fore.RED + Style.BRIGHT +
                         f"  This will make {len(selected)} real system changes. Type YES to continue: "
                         + Style.RESET_ALL).strip()
        if confirm != "YES":
            print(Fore.YELLOW + "Cancelled." + Style.RESET_ALL)
            return

    ok_count = 0
    fail_count = 0
    for fid in sorted(selected):
        f = by_id(fid)
        if not f:
            continue
        try:
            result = f.apply(ctx)
            color = Fore.GREEN if result.ok else Fore.YELLOW
            print(f"  {color}[{'OK' if result.ok else 'WARN'}]{Style.RESET_ALL} {f.name}: {result.message}")
            ok_count += 1 if result.ok else 0
            fail_count += 0 if result.ok else 1
        except SystemActionError as exc:
            print(f"  {Fore.RED}[FAIL]{Style.RESET_ALL} {f.name}: {exc}")
            fail_count += 1

    print()
    print(Fore.CYAN + f"Done. {ok_count} applied, {fail_count} warnings/failures. "
                       f"Log: {ctx.log_path}" + Style.RESET_ALL)
    input("\n  (press enter to continue)")
