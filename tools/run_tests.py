"""Run the unit tests on Windows, including English-only CI machines."""
from pathlib import Path
import sys
import unittest


def main():
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    from app import art

    # Keep the installed fonts and packaged renderer untouched. The tests check
    # layout and text calls, not glyph coverage or a particular font's pixels.
    for role, names in art.TYPEFACES.items():
        if any((art.FONTS / name).is_file() for name in names):
            continue
        replacement = next(
            name for name in ("segoeui.ttf", "arial.ttf") if (art.FONTS / name).is_file()
        )
        print(f"Test-only fallback for {role}: {replacement}. "
              "Chinese glyph coverage is not tested.", flush=True)
        art.TYPEFACES[role] = (*names, replacement)

    suite = unittest.defaultTestLoader.discover(str(root / "tests"))
    if not suite.countTestCases():
        raise SystemExit("No unit tests were discovered.")
    return 0 if unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
