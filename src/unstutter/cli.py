"""unstutter: find and fix MP4/MOV files whose sound and picture are stored far apart."""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from collections.abc import Iterator
from dataclasses import asdict
from pathlib import Path

from . import __version__, bench, demo
from .fix import FixFailed, fix
from .layout import NotReadable, Report, inspect

VIDEOS = {".mp4", ".mov", ".m4v", ".qt"}


def videos(paths: list[Path], skip: Path | None = None) -> Iterator[tuple[Path, Path]]:
    """(file, name to give its copy)"""
    for path in paths:
        if path.is_dir():
            for p in sorted(path.rglob("*")):
                if p.suffix.lower() in VIDEOS and p.is_file() and not p.name.startswith(".") and not (skip and p.resolve().is_relative_to(skip)):
                    yield p, p.relative_to(path)
        else:
            yield path, Path(path.name)


def look(path: Path) -> Report | None:
    try:
        return inspect(path)
    except (NotReadable, OSError) as e:
        print(f"skipped    {path}: {e}", file=sys.stderr)
        return None


def check(a: argparse.Namespace) -> int:
    bad = total = 0
    for path, _ in videos(a.paths):
        if not (r := look(path)):
            continue
        total, bad = total + 1, bad + r.scattered
        if a.json:
            print(json.dumps({"file": str(path), "scattered": r.scattered, **asdict(r)}))
        elif r.scattered or not a.quiet:
            print(f"{'SCATTERED' if r.scattered else 'ok':10} {r.gap / 1e6:7.2f} MB apart  {'' if r.index_first else '(index at end) '}{path}")
    if not a.json:
        print(f"{bad} of {total} files have sound and picture far apart")
    return 1 if bad else 0


def fix_all(a: argparse.Namespace) -> int:
    failed = made = 0
    claimed: set[Path] = set()
    for path, name in videos(a.paths, a.out.resolve()):
        if not (r := look(path)) or not r.scattered:
            continue
        target = a.out / name
        if target in claimed:
            print(f"FAILED     {path}: another file already uses the name {target}", file=sys.stderr)
            failed += 1
            continue
        claimed.add(target)
        if target.exists() and target.stat().st_mtime >= path.stat().st_mtime:
            print(f"done before {path}")
        elif a.dry_run:
            print(f"would fix  {path} -> {target}")
        else:
            try:
                fix(path, target)
                made += 1
                print(f"fixed      {path} -> {target}")
            except (FixFailed, OSError) as e:
                failed += 1
                print(f"FAILED     {path}: {e}", file=sys.stderr)
    print(f"{made} fixed, {failed} failed")
    return 1 if failed else 0


def benchmark(a: argparse.Namespace) -> int:
    with tempfile.TemporaryDirectory() as folder:
        for path in a.files:
            copy = Path(folder) / f"copy{path.suffix}"
            try:
                fix(path, copy)
                rows = [(label, inspect(p), bench.play(p)) for label, p in (("original", path), ("fixed", copy))]
            except (FixFailed, NotReadable, OSError) as e:
                print(f"FAILED     {path}: {e}", file=sys.stderr)
                return 1
            finally:
                copy.unlink(missing_ok=True)
            print(path)
            for label, r, p in rows:
                print(f"  {label:9} {r.gap / 1e6:6.2f} MB apart  {p.requests:4} requests  {p.sent:.2f}x the file size sent")
    return 0


def make_demo(a: argparse.Namespace) -> int:
    if a.file.exists():
        print(f"{a.file} already exists", file=sys.stderr)
        return 1
    try:
        demo.make(a.file)
    except (FixFailed, OSError) as e:
        print(f"FAILED     {e}", file=sys.stderr)
        return 1
    print(f"made {a.file}; now try: unstutter bench {a.file}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="unstutter", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(required=True, metavar="COMMAND")
    c = commands.add_parser("check", help="say which files are laid out badly (exit code 1 if any are)")
    c.add_argument("paths", nargs="+", type=Path, help="files or folders")
    c.add_argument("--json", action="store_true", help="one JSON object a line")
    c.add_argument("-q", "--quiet", action="store_true", help="only list files with the problem")
    c.set_defaults(run=check)
    c = commands.add_parser("fix", help="write fixed copies; originals are never changed")
    c.add_argument("paths", nargs="+", type=Path, help="files or folders")
    c.add_argument("--out", type=Path, required=True, help="folder for the copies")
    c.add_argument("--dry-run", action="store_true", help="only say what would be fixed")
    c.set_defaults(run=fix_all)
    c = commands.add_parser("bench", help="count the requests a player makes before and after")
    c.add_argument("files", nargs="+", type=Path)
    c.set_defaults(run=benchmark)
    c = commands.add_parser("demo", help="make a badly laid out test video")
    c.add_argument("file", type=Path)
    c.set_defaults(run=make_demo)
    a = parser.parse_args(argv)
    return a.run(a)
