"""Focused tests for the additional performance controls."""

import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.system import ActionResult, RunContext
from features.catalog import (
    FEATURES, _PERF_ADVANCED_TWEAKS, _PERF_STARTUP_ENTRIES, _PERF_STARTUP_KEY,
    _remove_optional_startup_entry,
)


def test_adds_exactly_50_opt_in_performance_controls():
    startup = [feature for feature in FEATURES if feature.id.startswith("perf.autostart.")]
    advanced = [feature for feature in FEATURES if feature.id in {
        entry[0] for entry in _PERF_ADVANCED_TWEAKS
    }]
    assert len(_PERF_STARTUP_ENTRIES) == 45
    assert len(_PERF_ADVANCED_TWEAKS) == 5
    assert len(startup) + len(advanced) == 50
    assert all(feature.category == "PERF" for feature in startup + advanced)
    assert all(feature.risk == "moderate" and feature.reversible for feature in startup + advanced)
    assert len({feature.id for feature in startup + advanced}) == 50


def test_missing_startup_value_is_a_logged_no_op():
    ctx = RunContext()
    with patch("features.catalog.reg_read", return_value=None), \
            patch("features.catalog.reg_delete") as delete, \
            patch.object(ctx, "log") as log:
        result = _remove_optional_startup_entry(ctx, "NotInstalled")

    assert result.ok
    assert "nothing changed" in result.message
    log.assert_called_once()
    delete.assert_not_called()


def test_existing_startup_value_is_removed_from_current_user_run_key():
    expected = ActionResult(True, "Deleted value")
    ctx = RunContext()
    with patch("features.catalog.reg_read", return_value="app.exe"), \
            patch("features.catalog.reg_delete", return_value=expected) as delete:
        result = _remove_optional_startup_entry(ctx, "ExampleApp")

    assert result is expected
    delete.assert_called_once_with(ctx, _PERF_STARTUP_KEY, "ExampleApp")


if __name__ == "__main__":
    tests = [value for name, value in globals().items() if name.startswith("test_")]
    for test in tests:
        test()
        print(f"PASS  {test.__name__}")
    print(f"\n{len(tests)} passed, 0 failed")
