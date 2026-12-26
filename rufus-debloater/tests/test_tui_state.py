"""
Pure-logic tests for ui/tui.py — no real terminal needed. Covers cursor
movement, selection toggling, tab/category navigation, and the apply path
in dry-run, by feeding synthetic key tokens straight into _handle_key.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.system import RunContext
from ui.tui import (
    AppState, Screen, TABS, _apply_many, _handle_key, _move, _toggle,
    _truncate, _visible_len,
)
from features.catalog import FEATURES, get_categories, by_category


def test_move_clamps_within_bounds():
    assert _move(0, -1, 5) == 0
    assert _move(4, 1, 5) == 4
    assert _move(2, 1, 5) == 3
    assert _move(0, 0, 0) == 0


def test_toggle_adds_and_removes():
    s = set()
    _toggle(s, "a")
    assert "a" in s
    _toggle(s, "a")
    assert "a" not in s


def test_tab_cycles_through_all_tabs():
    st = AppState(ctx=RunContext(dry_run=True))
    start = st.tab
    for _ in range(len(TABS)):
        _handle_key(st, "TAB")
    assert st.tab == start  # full cycle returns to start


def test_enter_category_then_toggle_feature_and_back():
    st = AppState(ctx=RunContext(dry_run=True))
    cats = get_categories()
    assert cats, "catalog must have categories"
    first_cat = cats[0]
    feats = by_category(first_cat)
    assert feats

    _handle_key(st, "ENTER")  # open category under cursor (index 0)
    assert st.in_category == first_cat

    _handle_key(st, "SPACE")  # toggle first feature in that category
    assert feats[0].id in st.selected

    _handle_key(st, "SPACE")  # toggle off
    assert feats[0].id not in st.selected

    _handle_key(st, "BACKSPACE")
    assert st.in_category is None


def test_select_all_safe_from_categories_tab():
    st = AppState(ctx=RunContext(dry_run=True))
    _handle_key(st, "a")
    safe_ids = {f.id for f in FEATURES if f.risk == "safe"}
    assert st.selected == safe_ids
    assert st.status


def test_apply_flow_dry_run_populates_results_and_switches_to_logs():
    st = AppState(ctx=RunContext(dry_run=True))
    st.selected = {FEATURES[0].id, FEATURES[1].id}

    quit1 = _handle_key(st, "A")
    assert quit1 is False
    assert st.confirm_apply is True

    quit2 = _handle_key(st, "y")
    assert quit2 is False
    assert st.confirm_apply is False
    assert len(st.last_results) == 2
    assert st.tab == TABS.index("Logs")
    for feature, ok, msg in st.last_results:
        assert ok is True  # dry-run apply() always reports ok


def test_apply_confirm_cancel_keeps_selection_and_runs_nothing():
    st = AppState(ctx=RunContext(dry_run=True))
    st.selected = {FEATURES[0].id}
    _handle_key(st, "A")
    assert st.confirm_apply is True
    _handle_key(st, "n")
    assert st.confirm_apply is False
    assert st.last_results == []
    assert st.selected == {FEATURES[0].id}  # untouched


def test_apply_many_direct_dry_run_all_features_smoke():
    ctx = RunContext(dry_run=True)
    ids = [f.id for f in FEATURES]
    results = _apply_many(ctx, ids)
    assert len(results) == len(FEATURES)
    assert all(ok for _f, ok, _msg in results)


def test_quit_key_signals_exit():
    st = AppState(ctx=RunContext(dry_run=True))
    assert _handle_key(st, "q") is True
    assert _handle_key(st, "x") is False


def test_selection_tab_moves_and_removes_highlighted_feature():
    st = AppState(ctx=RunContext(dry_run=True), tab=1)
    st.selected = {FEATURES[0].id, FEATURES[1].id}
    _handle_key(st, "DOWN")
    _handle_key(st, "SPACE")
    assert len(st.selected) == 1
    assert st.selection_cursor == 0


def test_restore_requires_confirmation_and_can_be_cancelled():
    st = AppState(ctx=RunContext(dry_run=True), tab=TABS.index("Backups"))
    _handle_key(st, "r")
    assert st.confirm_restore is True
    _handle_key(st, "n")
    assert st.confirm_restore is False


def test_screen_box_clips_long_lines_to_terminal_width():
    screen = Screen(20, 1)
    screen.box_line("A feature name that is too long")
    assert _visible_len(screen.lines[0]) == 20


def test_truncate_preserves_color_without_exceeding_width():
    colored = "\x1b[32mLong colored feature\x1b[0m"
    clipped = _truncate(colored, 7)
    assert _visible_len(clipped) == 7
    assert clipped.endswith("\x1b[0m")


if __name__ == "__main__":
    import traceback
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    passed, failed = 0, 0
    for t in tests:
        try:
            t()
            print(f"PASS  {t.__name__}")
            passed += 1
        except Exception:
            print(f"FAIL  {t.__name__}")
            traceback.print_exc()
            failed += 1
    print(f"\n{passed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
