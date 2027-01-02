#!/usr/bin/env python3
"""Link src/ into each addons21 folder listed in config.py.

Usage (run in the environment created by `uv sync`, which provides aqt):
    uv run tools/link_addon.py          create the links
    uv run tools/link_addon.py unlink   remove the links (targets are kept)
"""

import subprocess
import sys
from pathlib import Path

from config import ADDONS21_DIRS, PACKAGE

SRC = Path(__file__).resolve().parent.parent / "src"


def is_link(path: Path) -> bool:
    return path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction())


def remove_link(path: Path) -> None:
    # Remove a junction with rmdir and a symlink with unlink (contents are kept).
    if hasattr(path, "is_junction") and path.is_junction() and not path.is_symlink():
        path.rmdir()
    else:
        path.unlink()


def create_link(dest: Path) -> None:
    try:
        dest.symlink_to(SRC, target_is_directory=True)
    except OSError:
        if sys.platform != "win32":
            raise
        # Fallback for when symlinks cannot be created on Windows.
        subprocess.run(["cmd", "/c", "mklink", "/J", str(dest), str(SRC)], check=True)


def main() -> int:
    if len(sys.argv) > 2 or (len(sys.argv) == 2 and sys.argv[1] != "unlink"):
        print(__doc__)
        return 2
    unlink = len(sys.argv) == 2

    if not ADDONS21_DIRS:
        print("error: set the addons21 paths in ADDONS21_DIRS in tools/config.py")
        return 1
    if not (SRC / "__init__.py").exists():
        print(f"error: no __init__.py found in {SRC}")
        return 1

    failed = False
    for addons21_dir in ADDONS21_DIRS:
        dest = Path(addons21_dir).expanduser() / PACKAGE
        if unlink:
            if not is_link(dest):
                print(f"skip: no link at: {dest}")
            else:
                remove_link(dest)
                print(f"removed: {dest}")
        elif is_link(dest) and dest.resolve() == SRC:
            print(f"already linked: {dest}")
        elif dest.exists() or is_link(dest):
            # Never overwrite a real file/folder or a link to somewhere else.
            print(f"error: already exists (please check manually): {dest}")
            failed = True
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            try:
                create_link(dest)
            except (OSError, subprocess.CalledProcessError) as e:
                print(f"error: failed to create link: {dest} ({e})")
                failed = True
            else:
                print(f"linked: {dest} -> {SRC}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
