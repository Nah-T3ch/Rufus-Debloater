"""Tests for the GUI catalog's category and search filtering."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from features.catalog import FEATURES
from ui.gui import filter_features


def test_filter_features_searches_names_case_insensitively():
    matches = filter_features(FEATURES, "ALL", "REMOVE: XBOX APP (LEGACY)")
    assert matches
    assert all("xbox app" in feature.name.casefold() for feature in matches)


def test_filter_features_combines_category_and_description_search():
    matches = filter_features(FEATURES, "PRIVACY", "diagnostic data")
    assert matches
    assert all(feature.category == "PRIVACY" for feature in matches)
    assert all("diagnostic data" in feature.description.casefold() for feature in matches)


def test_filter_features_returns_empty_for_no_match():
    assert filter_features(FEATURES, "ALL", "no-such-feature-42") == []


if __name__ == "__main__":
    tests = [value for name, value in globals().items() if name.startswith("test_")]
    for test in tests:
        test()
        print(f"PASS  {test.__name__}")
    print(f"\n{len(tests)} passed, 0 failed")
