"""Write a rearranged copy with ffmpeg, and prove that nothing but the order changed."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from .layout import inspect


class FixFailed(RuntimeError):
    pass


def run(*command: str) -> str:
    try:
        done = subprocess.run(command, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    except FileNotFoundError as e:
        raise FixFailed(f"{command[0]} is not installed") from e
    if done.returncode:
        raise FixFailed((done.stderr.strip().splitlines() or ["ffmpeg failed"])[-1])
    return done.stdout


def fingerprint(path: Path) -> str:
    """One checksum for the compressed picture and one for the sound"""
    return run("ffmpeg", "-v", "error", "-i", f"file:{path}", "-map", "0:v:0", "-map", "0:a:0?", "-c", "copy",
               "-f", "streamhash", "-hash", "sha256", "-")


def fix(source: Path, target: Path) -> None:
    """Copy source to target with sound and picture side by side and the index first. The source is only read."""
    if target.exists() and target.samefile(source):
        raise FixFailed("the copy would replace the original")
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.name}.{os.getpid()}.part")
    codec = run("ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_name", "-of", "csv=p=0",
                f"file:{source}").strip().strip(",")
    try:
        run("ffmpeg", "-v", "error", "-y", "-i", f"file:{source}", "-map", "0:v:0", "-map", "0:a:0?", "-c", "copy",
            "-map_metadata", "0", *(["-tag:v", "hvc1"] if codec == "hevc" else []),  # Apple players insist on hvc1
            "-movflags", "+faststart", "-f", "mov" if source.suffix.lower() in (".mov", ".qt") else "mp4", f"file:{tmp}")
        if fingerprint(source) != fingerprint(tmp):
            raise FixFailed("the copy's sound or picture differs from the original")
        if inspect(tmp).scattered:
            raise FixFailed("still scattered after rearranging")
        times = source.stat()
        os.utime(tmp, ns=(times.st_atime_ns, times.st_mtime_ns))
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)
