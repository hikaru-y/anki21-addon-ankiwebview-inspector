#!/usr/bin/env python3
"""Build dist/<package>.ankiaddon from src/.

Excludes Anki's meta.json, __pycache__, tool caches (.mypy_cache and
.ruff_cache) and *.log files, then adds manifest.json, README.md and
LICENSE from the repository root. The package name defaults to the
PACKAGE in config.py and can be overridden with $ANKI_ADDON_PACKAGE.
"""

import os
import zipfile
from pathlib import Path

PACKAGE = os.environ.get("ANKI_ADDON_PACKAGE") or "ankiwebview_inspector"
ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
EXCLUDED_DIRS = {"__pycache__", ".mypy_cache", ".ruff_cache"}
EXCLUDED_SUFFIXES = {".log", ".pyc", ".pyo"}
EXTRA_FILES = ["manifest.json", "README.md", "LICENSE"]


def main() -> int:
    missing = [name for name in EXTRA_FILES if not (ROOT / name).is_file()]
    if not SRC.is_dir() or missing:
        print(f"error: src/ or {[str(ROOT / name) for name in missing]} not found")
        return 1

    output_dir = ROOT / "dist"
    output_dir.mkdir(exist_ok=True)
    output = output_dir / f"{PACKAGE}.ankiaddon"
    print(f"Building {output.name} ...")
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(SRC.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(SRC)
            if rel == Path("meta.json"):
                continue
            if any(part in EXCLUDED_DIRS for part in rel.parts):
                continue
            if path.suffix in EXCLUDED_SUFFIXES:
                continue
            archive.write(path, rel.as_posix())
        for name in EXTRA_FILES:
            archive.write(ROOT / name, name)
    print("Build done!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
