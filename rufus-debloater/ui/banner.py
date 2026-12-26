"""
ui/banner.py — startup animation: rainbow ASCII art banner, colorama-based.

No external art/font libraries (pyfiglet etc.) required — the art is
baked in as a raw multi-line string so the tool has zero network/font
dependencies at runtime. Colors cycle per-frame across the ANSI rainbow
to give a "loading" animation feel in a plain terminal.
"""

from __future__ import annotations

import shutil
import sys
import time

from colorama import Fore, Style, init as colorama_init

colorama_init(autoreset=True)

ART = r"""
 ____        ____               ____       __    __            __
/ __ \__  __/ __/_  _______    / __ \___  / /_  / /___  ____ _/ /____  _____
/ /_/ / / / / /_/ / / / ___/   / / / / _ \/ __ \/ / __ \/ __ `/ __/ _ \/ ___/
/ _, _/ /_/ / __/ /_/ (__  )   / /_/ /  __/ /_/ / / /_/ / /_/ / /_/  __/ /
/_/ |_|\__,_/_/  \__,_/____/   /_____/\___/_.___/_/\____/\__,_/\__/\___/_/
""".strip("\n")

_RAINBOW = [Fore.RED, Fore.YELLOW, Fore.GREEN, Fore.CYAN, Fore.BLUE, Fore.MAGENTA]


def _colorize_line(line: str, offset: int) -> str:
    out = []
    color_count = len(_RAINBOW)
    for i, ch in enumerate(line):
        color = _RAINBOW[(i + offset) % color_count]
        out.append(f"{color}{ch}{Style.RESET_ALL}")
    return "".join(out)


def _boxed(lines: list[str]) -> list[str]:
    width = max(len(l) for l in lines) + 4
    top = "┌" + "─" * width + "┐"
    bot = "└" + "─" * width + "┘"
    body = []
    for l in lines:
        pad = width - len(l) - 2
        body.append("│  " + l + " " * pad + " │")
    return [top, ""] + body + ["", bot]


def show(animate: bool = True, frames: int = 18, fps: float = 24.0) -> None:
    """Render the rainbow banner. Animates a scrolling color wave unless
    animate=False (used in --no-anim / non-tty / CI contexts)."""
    art_lines = ART.split("\n")
    boxed_lines = _boxed(art_lines)

    term_width = shutil.get_terminal_size(fallback=(100, 24)).columns
    is_tty = sys.stdout.isatty()

    if not animate or not is_tty:
        for line in boxed_lines:
            print(_colorize_line(line, 0) if line.strip() else line)
        print()
        return

    delay = 1.0 / fps
    for frame in range(frames):
        sys.stdout.write("\x1b[s")  # save cursor
        for line in boxed_lines:
            rendered = _colorize_line(line, frame * 2) if line.strip() else line
            sys.stdout.write(rendered.center(term_width) if term_width > len(line) else rendered)
            sys.stdout.write("\n")
        sys.stdout.flush()
        time.sleep(delay)
        if frame != frames - 1:
            sys.stdout.write(f"\x1b[{len(boxed_lines)}A")  # cursor up to redraw
    print()
    subtitle = "Windows 10 / 11 Debloater  —  100+ reversible tweaks, zero guesswork"
    print(Style.BRIGHT + Fore.WHITE + subtitle.center(term_width) + Style.RESET_ALL)
    print()
