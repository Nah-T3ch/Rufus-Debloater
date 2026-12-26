"""
ui/tui.py — full-screen, single-keypress terminal dashboard.

Layout modeled on the reference screenshot (binsider-style ELF inspector):
a thin header line, a tab bar, one big bordered frame holding a centered
logo block + a compact "session" stat box + a scrollable table, and a
bottom key-hint bar. Everything repaints in place (alt-screen buffer),
driven by single keypresses — no `input()` + Enter anywhere.

Pure stdlib + colorama. No curses dependency (curses isn't in the stdlib
on Windows), so this hand-rolls raw-mode key reading for both platforms:
  - Windows: msvcrt.getwch()
  - POSIX:   termios/tty raw mode + ANSI escape parsing

State transitions (`_move`, `_toggle`, `_apply_many`) are plain functions
with no I/O, so they're unit-testable without a real terminal — see
tests/test_tui_state.py.
"""

from __future__ import annotations

import re
import shutil
import sys
from dataclasses import dataclass, field
from typing import Optional

from colorama import Fore, Back, Style

from core.system import RunContext, SystemActionError, is_admin, IS_WINDOWS
from features.catalog import FEATURES, Feature, get_categories, by_category, by_id

# --------------------------------------------------------------------------
# Terminal control
# --------------------------------------------------------------------------

ALT_ON = "\x1b[?1049h"
ALT_OFF = "\x1b[?1049l"
CURSOR_HIDE = "\x1b[?25l"
CURSOR_SHOW = "\x1b[?25h"
HOME = "\x1b[H"
CLEAR = "\x1b[2J"


def _enter_screen() -> None:
    sys.stdout.write(ALT_ON + CURSOR_HIDE + CLEAR + HOME)
    sys.stdout.flush()


def _exit_screen() -> None:
    sys.stdout.write(CURSOR_SHOW + ALT_OFF)
    sys.stdout.flush()


def read_key() -> str:
    """Block for one keypress, return a normalized token:
    UP/DOWN/LEFT/RIGHT/ENTER/BACKSPACE/TAB/ESC/SPACE, or the raw char."""
    if IS_WINDOWS:
        import msvcrt
        ch = msvcrt.getwch()
        if ch in ("\x00", "\xe0"):
            ch2 = msvcrt.getwch()
            return {"H": "UP", "P": "DOWN", "K": "LEFT", "M": "RIGHT"}.get(ch2, "")
        if ch == "\r":
            return "ENTER"
        if ch == "\x08":
            return "BACKSPACE"
        if ch == "\t":
            return "TAB"
        if ch == "\x1b":
            return "ESC"
        if ch == " ":
            return "SPACE"
        return ch
    else:
        import termios
        import tty
        fd = sys.stdin.fileno()
        old = termios.tcgetattr(fd)
        try:
            tty.setraw(fd)
            ch = sys.stdin.read(1)
            if ch == "\x1b":
                rest = sys.stdin.read(1)
                if rest == "[":
                    code = sys.stdin.read(1)
                    return {"A": "UP", "B": "DOWN", "C": "RIGHT", "D": "LEFT"}.get(code, "ESC")
                return "ESC"
            if ch in ("\r", "\n"):
                return "ENTER"
            if ch in ("\x7f", "\x08"):
                return "BACKSPACE"
            if ch == "\t":
                return "TAB"
            if ch == " ":
                return "SPACE"
            return ch
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)


def stdin_is_interactive() -> bool:
    try:
        return sys.stdin.isatty() and sys.stdout.isatty()
    except Exception:
        return False


# --------------------------------------------------------------------------
# Drawing primitives
# --------------------------------------------------------------------------

DIM = Style.DIM
BR = Style.BRIGHT
RS = Style.RESET_ALL
WHITE = Fore.WHITE
CYAN = Fore.CYAN
GREEN = Fore.GREEN
YELLOW = Fore.YELLOW
RED = Fore.RED
MAGENTA = Fore.MAGENTA


def _visible_len(s: str) -> int:
    """Length of a string ignoring ANSI escape codes."""
    out, i, n = 0, 0, len(s)
    while i < n:
        if s[i] == "\x1b":
            match = re.match(r"\x1b\[[0-?]*[ -/]*[@-~]", s[i:])
            i += len(match.group()) if match else 1
        else:
            out += 1
            i += 1
    return out


def _truncate(s: str, width: int) -> str:
    if width <= 0:
        return ""
    out = []
    visible = 0
    i = 0
    while i < len(s) and visible < width:
        if s[i] == "\x1b":
            match = re.match(r"\x1b\[[0-?]*[ -/]*[@-~]", s[i:])
            if match:
                out.append(match.group())
                i += len(match.group())
                continue
        out.append(s[i])
        visible += 1
        i += 1
    if i < len(s):
        out.append(RS)
    return "".join(out)


def _pad(s: str, width: int, align: str = "left") -> str:
    s = _truncate(s, width)
    vis = _visible_len(s)
    gap = max(0, width - vis)
    if align == "center":
        left = gap // 2
        right = gap - left
        return " " * left + s + " " * right
    if align == "right":
        return " " * gap + s
    return s + " " * gap


class Screen:
    """Accumulates lines for one frame, then flushes in a single write."""

    def __init__(self, width: int, height: int):
        self.width = width
        self.height = height
        self.lines: list[str] = []

    def line(self, text: str = "") -> None:
        self.lines.append(text)

    def rule(self, left: str = "├", mid: str = "─", right: str = "┤") -> None:
        self.line(f"{DIM}{left}{mid * (self.width - 2)}{right}{RS}")

    def box_top(self) -> None:
        self.line(f"{DIM}┌{'─' * (self.width - 2)}┐{RS}")

    def box_bottom(self) -> None:
        self.line(f"{DIM}└{'─' * (self.width - 2)}┘{RS}")

    def box_line(self, content: str = "", align: str = "left") -> None:
        inner_w = self.width - 4
        self.line(f"{DIM}│{RS} {_pad(content, inner_w, align)} {DIM}│{RS}")

    def flush(self) -> None:
        # Pad/trim to exact height so old frame content never bleeds through.
        out = self.lines[: self.height]
        while len(out) < self.height:
            out.append("")
        sys.stdout.write(HOME + "\n".join(out))
        sys.stdout.flush()


# --------------------------------------------------------------------------
# App state
# --------------------------------------------------------------------------

TABS = ["Categories", "Selection", "Backups", "Logs"]
CATEGORY_LABELS = {
    "BLOAT": "Bloatware / UWP",
    "PRIVACY": "Privacy & Telemetry",
    "SVC": "Services",
    "STARTUP": "Startup entries",
    "UI": "Explorer / UI",
    "NET": "Network",
    "PERF": "Performance",
}
RISK_COLOR = {"safe": GREEN, "moderate": YELLOW}


@dataclass
class AppState:
    ctx: RunContext
    selected: set[str] = field(default_factory=set)
    tab: int = 0
    cat_cursor: int = 0
    selection_cursor: int = 0
    feat_cursor: dict = field(default_factory=dict)  # category -> cursor index
    in_category: Optional[str] = None
    confirm_apply: bool = False
    confirm_restore: bool = False
    status: str = ""
    last_results: list[tuple[Feature, bool, str]] = field(default_factory=list)

    def categories(self) -> list[str]:
        return get_categories()


def _move(cursor: int, delta: int, length: int) -> int:
    """Pure cursor-movement helper — clamped, wraps nowhere (stays in bounds)."""
    if length == 0:
        return 0
    return max(0, min(length - 1, cursor + delta))


def _toggle(selected: set, fid: str) -> set:
    """Pure toggle helper, returns the same set mutated (kept for clarity)."""
    if fid in selected:
        selected.remove(fid)
    else:
        selected.add(fid)
    return selected


def _apply_many(ctx: RunContext, ids: list[str]) -> list[tuple[Feature, bool, str]]:
    """Apply every feature id; never raises — failures are captured as rows."""
    results = []
    for fid in ids:
        f = by_id(fid)
        if not f:
            continue
        try:
            r = f.apply(ctx)
            results.append((f, r.ok, r.message))
        except SystemActionError as exc:
            results.append((f, False, str(exc)))
    return results


# --------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------

def render(state: AppState) -> None:
    cols, rows = shutil.get_terminal_size(fallback=(100, 32))
    cols = max(cols, 50)
    rows = max(rows, 18)
    scr = Screen(cols, rows)

    mode = f"{GREEN}PREVIEW ONLY{RS}" if state.ctx.dry_run else f"{RED}{BR}LIVE MODE{RS}"
    privilege = f"{GREEN}ADMIN{RS}" if is_admin() else f"{YELLOW}STANDARD USER{RS}"
    left = f" {BR}{WHITE}RUFUS{RS} {CYAN}◆{RS} {BR}DEBLOATER{RS}  {DIM}WINDOWS TOOLKIT{RS}"
    right = f"{mode}  {privilege} "
    scr.line(left + " " * max(1, cols - _visible_len(left) - _visible_len(right)) + right)

    tab_bits = []
    for i, t in enumerate(TABS):
        if i == state.tab:
            tab_bits.append(f"{BR}{Back.CYAN}{Fore.BLACK} {t.upper()} {RS}")
        else:
            tab_bits.append(f"{DIM} {t.upper()} {RS}")
    scr.line(f" {DIM}WORKSPACE{RS}  " + f"{DIM}│{RS}".join(tab_bits))

    scr.box_top()

    if state.confirm_apply or state.confirm_restore:
        _render_confirm(scr, state)
    elif state.tab == 0:
        _render_categories(scr, state)
    elif state.tab == 1:
        _render_selection(scr, state)
    elif state.tab == 2:
        _render_backups(scr, state)
    else:
        _render_logs(scr, state)

    scr.box_bottom()
    scr.line(_status_bar(state, cols))
    scr.flush()


def _render_categories(scr: Screen, state: AppState) -> None:
    if state.in_category:
        _render_category_detail(scr, state)
        return

    scr.box_line(f"{BR}Your Windows, your call.{RS}  {DIM}Choose a category to explore individual, documented tweaks.{RS}")
    scr.box_line(f"{DIM}{len(FEATURES)} available tweaks   ·   {len(get_categories())} categories   ·   {len(state.selected)} selected   ·   log: {state.ctx.log_path.name}{RS}")
    scr.rule()
    scr.box_line(f"{DIM}  {'CATEGORY':<25} {'TWEAKS':>3}   {'QUEUED':>3}   COVERAGE{RS}")
    cats = state.categories()
    inner = scr.width - 4
    bar_width = max(3, min(18, inner - 57))
    for i, cat in enumerate(cats):
        label = CATEGORY_LABELS.get(cat, cat)
        features = by_category(cat)
        count = len(features)
        sel_in_cat = sum(1 for feature in features if feature.id in state.selected)
        filled = round(bar_width * sel_in_cat / count) if count else 0
        bar = f"{CYAN}{'━' * filled}{DIM}{'─' * (bar_width - filled)}{RS}"
        row = f"  {label:<25} {count:>3}   {sel_in_cat:>3}   {bar}"
        if i == state.cat_cursor:
            scr.box_line(f"{Back.CYAN}{Fore.BLACK}{row}{RS}")
        else:
            scr.box_line(f"{WHITE}{row}{RS}")
    scr.box_line()
    scr.box_line(f"{DIM}Selected tweaks stay queued while you browse. Nothing changes until you confirm Apply.{RS}")
    pad = max(0, (scr.height - len(scr.lines) - 2))
    for _ in range(pad):
        scr.box_line()


def _render_category_detail(scr: Screen, state: AppState) -> None:
    cat = state.in_category
    feats = by_category(cat)
    cursor = state.feat_cursor.get(cat, 0)
    selected_count = sum(1 for feature in feats if feature.id in state.selected)
    scr.box_line(f"{BR}{CATEGORY_LABELS.get(cat, cat)}{RS}  {DIM}{len(feats)} tweaks  ·  {selected_count} queued{RS}")
    scr.box_line(f"{DIM}Press Backspace to return to categories. Space toggles a tweak in your selection.{RS}")
    scr.rule()

    inner = scr.width - 4
    name_width = max(18, inner - 28)
    scr.box_line(f"{DIM}  {'FEATURE':<{name_width}} {'RISK':<11} REVERSIBLE{RS}")
    visible_rows = max(1, scr.height - len(scr.lines) - 8)
    start = max(0, min(cursor - visible_rows // 2, max(0, len(feats) - visible_rows)))
    end = min(len(feats), start + visible_rows)

    for i in range(start, end):
        f = feats[i]
        chosen = f.id in state.selected
        mark = f"{GREEN}●{RS}" if chosen else f"{DIM}○{RS}"
        risk = RISK_COLOR.get(f.risk, WHITE)
        risk_label = "LOW" if f.risk == "safe" else "MODERATE"
        reversible = "YES" if f.reversible else "REINSTALL"
        row = f" {mark} {f.name:<{name_width}} {risk}{risk_label:<11}{RS} {DIM}{reversible}{RS}"
        if i == cursor:
            marker = "●" if chosen else "○"
            scr.box_line(f"{Back.CYAN}{Fore.BLACK}{_truncate(f' › {marker} {f.name:<{name_width - 2}} {risk_label:<11} {reversible}', inner)}{RS}")
        else:
            scr.box_line(row)

    scr.rule()
    desc_feat = feats[cursor] if feats else None
    if desc_feat:
        risk_text = "LOW RISK" if desc_feat.risk == "safe" else "MODERATE RISK"
        scr.box_line(f"{BR}{desc_feat.name}{RS}  {RISK_COLOR.get(desc_feat.risk, WHITE)}{risk_text}{RS}")
        for line in _wrap(desc_feat.description, inner - 2)[:2]:
            scr.box_line(f"{DIM}{line}{RS}")
    pad = max(0, (scr.height - len(scr.lines) - 2))
    for _ in range(pad):
        scr.box_line()


def _render_selection(scr: Screen, state: AppState) -> None:
    selected = sorted(state.selected)
    scr.box_line(f"{BR}Your selection{RS}  {DIM}{len(selected)} tweaks queued{RS}")
    scr.box_line(f"{DIM}Review the queue before applying. Press Space on a row to remove it.{RS}")
    scr.rule()
    if not state.selected:
        scr.box_line(f"{DIM}Nothing selected yet.{RS}")
        scr.box_line(f"{DIM}Open Categories, choose a group, then press Space on a tweak to add it.{RS}")
    else:
        cursor = max(0, min(state.selection_cursor, len(selected) - 1))
        state.selection_cursor = cursor
        visible_rows = max(1, scr.height - len(scr.lines) - 4)
        start = max(0, min(cursor - visible_rows // 2, max(0, len(selected) - visible_rows)))
        for i in range(start, min(len(selected), start + visible_rows)):
            fid = selected[i]
            f = by_id(fid)
            if f:
                row = f"  {f.name}  {DIM}{CATEGORY_LABELS.get(f.category, f.category)}{RS}"
                scr.box_line(f"{Back.CYAN}{Fore.BLACK} › {f.name}  {CATEGORY_LABELS.get(f.category, f.category)}{RS}"
                             if i == cursor else f"{GREEN} ●{RS}{row[2:]}")
        scr.box_line(f"{DIM}{start + 1}–{min(len(selected), start + visible_rows)} of {len(selected)}{RS}")
    pad = max(0, (scr.height - len(scr.lines) - 2))
    for _ in range(pad):
        scr.box_line()


def _render_backups(scr: Screen, state: AppState) -> None:
    from core.revert import _read_jsonl, REG_BACKUP_FILE, SVC_BACKUP_FILE
    reg = _read_jsonl(REG_BACKUP_FILE)
    svc = _read_jsonl(SVC_BACKUP_FILE)
    scr.box_line(f"{BR}Restore points{RS}  {DIM}Previous values are journaled before supported changes.{RS}")
    scr.rule()
    scr.box_line(f"{MAGENTA}{len(reg):>5}{RS}  registry value snapshots")
    scr.box_line(f"{MAGENTA}{len(svc):>5}{RS}  service start-type snapshots")
    scr.box_line()
    scr.box_line(f"{YELLOW}Restoring replays all recorded snapshots, oldest first.{RS}")
    scr.box_line(f"{DIM}Press R to review and confirm the restore before anything runs.{RS}")
    pad = max(0, (scr.height - len(scr.lines) - 2))
    for _ in range(pad):
        scr.box_line()


def _render_logs(scr: Screen, state: AppState) -> None:
    scr.box_line(f"{BR}Session log{RS}  {DIM}{state.ctx.log_path}{RS}")
    scr.rule("├", "─", "┤")
    if state.last_results:
        available = max(2, scr.height - len(scr.lines) - 4)
        visible = max(1, available // 2)
        for f, ok, msg in state.last_results[-visible:]:
            tag = f"{GREEN}DONE{RS}" if ok else f"{YELLOW}WARN{RS}"
            scr.box_line(f"{tag}  {f.name}")
            if len(scr.lines) < scr.height - 3:
                scr.box_line(f"      {DIM}{msg}{RS}")
    else:
        scr.box_line(f"{DIM}No actions have run in this session.{RS}")
    pad = max(0, (scr.height - len(scr.lines) - 2))
    for _ in range(pad):
        scr.box_line()


def _render_confirm(scr: Screen, state: AppState) -> None:
    restoring = state.confirm_restore
    n = len(state.selected)
    mode = "PREVIEW CHANGES" if state.ctx.dry_run else "APPLY LIVE CHANGES"
    pad_top = max(0, (scr.height - 12) // 2)
    for _ in range(pad_top):
        scr.box_line()
    if restoring:
        heading = "RESTORE FROM BACKUPS"
        detail = "This replays every recorded registry and service snapshot."
        accent = YELLOW
    else:
        heading = f"{mode}  ·  {n} TWEAK(S)"
        detail = "Review your queued tweaks before proceeding."
        accent = GREEN if state.ctx.dry_run else RED
    scr.box_line(f"{BR}{accent}{heading}{RS}", align="center")
    scr.box_line()
    scr.box_line(detail, align="center")
    scr.box_line()
    if not restoring:
        for feature_id in sorted(state.selected)[:3]:
            feature = by_id(feature_id)
            if feature:
                scr.box_line(f"{DIM}• {feature.name}{RS}", align="center")
        if n > 3:
            scr.box_line(f"{DIM}… and {n - 3} more{RS}", align="center")
    scr.box_line()
    scr.box_line(f"{BR}{GREEN}Y{RS}{BR}  CONFIRM{RS}          {BR}{RED}N / ESC{RS}{BR}  CANCEL{RS}", align="center")
    pad_bot = max(0, (scr.height - len(scr.lines) - 2))
    for _ in range(pad_bot):
        scr.box_line()


def _status_bar(state: AppState, cols: int) -> str:
    if state.confirm_apply or state.confirm_restore:
        hints = "Y confirm  ·  N / Esc cancel"
    elif state.in_category:
        hints = "↑↓ move  ·  Space toggle  ·  Backspace back  ·  D mode  ·  A apply  ·  Q quit"
    elif state.tab == 0:
        hints = "↑↓ move  ·  Enter open  ·  a add safe  ·  Tab view  ·  A apply  ·  D mode  ·  Q quit"
    elif state.tab == 1:
        hints = "↑↓ move  ·  Space remove  ·  C clear  ·  A apply  ·  Q quit"
    elif state.tab == 2:
        hints = "R restore  ·  Tab view  ·  Q quit"
    else:
        hints = "Tab view  ·  D mode  ·  Q quit"
    if state.status:
        hints = f"{state.status}  ·  {hints}"
    return f" {CYAN}›{RS} {_truncate(hints, max(1, cols - 5))}"


def _wrap(text: str, width: int) -> list[str]:
    words = text.split()
    lines, cur = [], ""
    for w in words:
        if len(cur) + len(w) + 1 > width:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        lines.append(cur)
    return lines


# --------------------------------------------------------------------------
# Main loop
# --------------------------------------------------------------------------

def run(ctx: RunContext) -> None:
    if not stdin_is_interactive():
        print("This view needs an interactive terminal (no pipe/redirect). "
              "Falling back to the classic menu.")
        from ui.menu import main_menu
        main_menu(ctx)
        return

    state = AppState(ctx=ctx)
    _enter_screen()
    try:
        while True:
            render(state)
            key = read_key()
            quit_requested = _handle_key(state, key)
            if quit_requested:
                break
    finally:
        _exit_screen()
        print(f"Exited. Log saved at: {ctx.log_path}")


def _handle_key(state: AppState, key: str) -> bool:
    """Returns True if the app should quit."""
    state.status = ""

    if state.confirm_apply or state.confirm_restore:
        if key in ("y", "Y"):
            if state.confirm_restore:
                from core.revert import restore_all
                try:
                    restore_all(state.ctx)
                    state.status = "restore pass complete"
                except SystemActionError as exc:
                    state.status = f"restore failed: {exc}"
                state.confirm_restore = False
            else:
                ids = sorted(state.selected)
                state.last_results = _apply_many(state.ctx, ids)
                state.confirm_apply = False
                state.tab = TABS.index("Logs")
        elif key in ("n", "N", "ESC"):
            state.confirm_apply = False
            state.confirm_restore = False
        return False

    if key in ("q", "Q"):
        return True

    if key == "TAB":
        state.tab = (state.tab + 1) % len(TABS)
        state.in_category = None
        return False

    if key in ("d", "D"):
        state.ctx.dry_run = not state.ctx.dry_run
        return False

    if key in ("A",):
        if state.selected:
            state.confirm_apply = True
        else:
            state.status = "nothing selected"
        return False

    if state.tab == 0:
        _handle_categories_key(state, key)
    elif state.tab == 1:
        ids = sorted(state.selected)
        if key == "UP":
            state.selection_cursor = _move(state.selection_cursor, -1, len(ids))
        elif key == "DOWN":
            state.selection_cursor = _move(state.selection_cursor, 1, len(ids))
        elif key in ("SPACE", "ENTER") and ids:
            state.selected.remove(ids[state.selection_cursor])
            state.selection_cursor = max(0, min(state.selection_cursor, len(state.selected) - 1))
            state.status = "removed from selection"
        elif key in ("c", "C"):
            state.selected.clear()
            state.selection_cursor = 0
            state.status = "selection cleared"
    elif state.tab == 2:
        if key in ("r", "R"):
            state.confirm_restore = True
    return False


def _handle_categories_key(state: AppState, key: str) -> None:
    cats = state.categories()

    if state.in_category:
        feats = by_category(state.in_category)
        cursor = state.feat_cursor.get(state.in_category, 0)
        if key == "UP":
            state.feat_cursor[state.in_category] = _move(cursor, -1, len(feats))
        elif key == "DOWN":
            state.feat_cursor[state.in_category] = _move(cursor, 1, len(feats))
        elif key in ("ENTER", "SPACE"):
            if feats:
                _toggle(state.selected, feats[cursor].id)
        elif key in ("BACKSPACE", "LEFT"):
            state.in_category = None
        return

    if key == "UP":
        state.cat_cursor = _move(state.cat_cursor, -1, len(cats))
    elif key == "DOWN":
        state.cat_cursor = _move(state.cat_cursor, 1, len(cats))
    elif key == "ENTER":
        if cats:
            state.in_category = cats[state.cat_cursor]
            state.feat_cursor.setdefault(state.in_category, 0)
    elif key in ("a", "RIGHT"):
        if key == "RIGHT" and cats:
            state.in_category = cats[state.cat_cursor]
            state.feat_cursor.setdefault(state.in_category, 0)
        elif key == "a":
            for f in FEATURES:
                if f.risk == "safe":
                    state.selected.add(f.id)
            state.status = "added all low-risk features"
