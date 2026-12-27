"""Make a small test video that is laid out badly on purpose, so anyone can see the problem without a phone video."""
from __future__ import annotations

import struct
import tempfile
from pathlib import Path

from .fix import run
from .layout import atoms, read_index, top_level, tracks


def scatter(source: Path, target: Path, seconds: float = 10) -> None:
    """Store each few seconds as all of the picture and then all of the sound. Source must have its index first."""
    index, first = read_index(source)
    if not first:
        raise ValueError("the index must come first")
    data = source.read_bytes()
    order = []  # (block of time, track, chunk, position, length)
    for number, track in enumerate(tracks(index)):
        i = 0
        for chunk, (position, count) in enumerate(zip(track.chunks, track.counts)):
            order.append((int(track.times[i] / track.scale // seconds), track.kind != "vide", number, chunk, position, sum(track.sizes[i:i + count])))
            i += count
    order.sort()
    with source.open("rb") as f:
        mdat = next(t for t in top_level(f, len(data)) if t[0] == b"mdat")
    body, moved = bytearray(), {}
    for *_, number, chunk, position, length in order:
        moved[number, chunk] = mdat[1] + mdat[2] + len(body)
        body += data[position:position + length]
    out = bytearray(data[:mdat[1] + mdat[2]])
    out[mdat[1]:mdat[1] + mdat[2]] = struct.pack(">I4s", len(body) + 8, b"mdat") if mdat[2] == 8 else struct.pack(">I4sQ", 1, b"mdat", len(body) + 16)

    def update(start: int, end: int, number: list[int]) -> None:
        for a in atoms(data, start, end):
            if a.kind in (b"moov", b"trak", b"mdia", b"minf", b"stbl"):
                number[0] += a.kind == b"trak"
                update(a.start, a.end, number)
            elif a.kind == b"stco":
                for chunk in range(struct.unpack_from(">I", data, a.start + 4)[0]):
                    struct.pack_into(">I", out, a.start + 8 + 4 * chunk, moved[number[0], chunk])

    update(0, mdat[1], [-1])
    target.write_bytes(out + body)


def make(target: Path, seconds: int = 30) -> None:
    with tempfile.TemporaryDirectory() as folder:
        tidy = Path(folder) / "tidy.mp4"
        run("ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=size=1280x720:rate=30:duration={seconds}", "-f", "lavfi", "-i",
            f"sine=frequency=440:duration={seconds}", "-c:v", "libx264", "-preset", "ultrafast", "-b:v", "8M", "-minrate", "8M", "-maxrate", "8M",
            "-bufsize", "8M", "-x264-params", "nal-hrd=cbr", "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart", str(tidy))
        scatter(tidy, target)
