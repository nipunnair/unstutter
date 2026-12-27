"""Read where an MP4/MOV file keeps its sound and picture. Only the index is read, so a 10 GB file takes moments."""
from __future__ import annotations

import struct
from array import array
from bisect import bisect_left
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

FAR_APART = 500_000  # bytes, or two of the largest pictures if that is more; see "Choosing the limit" in docs/how-it-works.md
CONTAINERS = {b"moov", b"trak", b"mdia", b"minf", b"stbl"}
MAX_INDEX = 1 << 30


class NotReadable(ValueError):
    """Not an MP4/MOV file with an ordinary index."""


@dataclass(frozen=True)
class Atom:
    kind: bytes
    start: int  # where its content begins
    end: int


@dataclass
class Track:
    kind: str  # "vide", "soun" or something else
    scale: int  # time units a second
    chunks: list[int]  # position of each chunk
    counts: list[int]  # samples in each chunk
    sizes: array  # bytes of each sample
    times: array  # start of each sample, in time units

    def samples(self) -> Iterator[tuple[float, int]]:
        """(seconds, position) of every sample"""
        i = 0
        for position, count in zip(self.chunks, self.counts):
            for _ in range(min(count, len(self.sizes) - i, len(self.times) - i)):
                yield self.times[i] / self.scale, position
                position += self.sizes[i]
                i += 1


@dataclass(frozen=True)
class Report:
    gap: int  # largest distance in bytes between picture and sound of the same moment
    biggest_picture: int  # bytes; even a perfect file has gaps of about this size
    index_first: bool
    has_sound: bool

    @property
    def scattered(self) -> bool:
        return self.gap > max(FAR_APART, 2 * self.biggest_picture)


def atoms(data: bytes, start: int, end: int) -> Iterator[Atom]:
    while start + 8 <= end:
        size, kind = struct.unpack_from(">I4s", data, start)
        head = 8
        if size == 1:
            if start + 16 > end:
                raise NotReadable("damaged index")
            size, head = struct.unpack_from(">Q", data, start + 8)[0], 16
        elif size == 0:
            size = end - start
        if size < head or start + size > end:
            raise NotReadable("damaged index")
        yield Atom(kind, start + head, start + size)
        start += size


def top_level(f: BinaryIO, length: int) -> list[tuple[bytes, int, int, int]]:
    """(kind, start, header size, total size) of the outermost atoms, without reading their content"""
    found, at = [], 0
    while at + 8 <= length:
        f.seek(at)
        size, kind = struct.unpack(">I4s", f.read(8))
        head = 8
        if size == 1:
            wide = f.read(8)
            if len(wide) < 8:
                raise NotReadable("cut short")
            size, head = struct.unpack(">Q", wide)[0], 16
        elif size == 0:
            size = length - at
        if size < head:
            raise NotReadable("not an MP4 or MOV file")
        found.append((kind, at, head, size))
        at += size
    return found


def find(data: bytes, atom: Atom, *path: bytes) -> Atom | None:
    for kind in path:
        atom = next((a for a in atoms(data, atom.start, atom.end) if a.kind == kind), None)  # type: ignore[assignment]
        if atom is None:
            return None
    return atom


def numbers(data: bytes, at: int, count: int, end: int, code: str = "I") -> array:
    values = array({"I": "I", "Q": "Q"}[code])
    if at + count * values.itemsize > end:
        raise NotReadable("damaged index")
    values.frombytes(data[at:at + count * values.itemsize])
    if struct.pack("=H", 1) != struct.pack(">H", 1):
        values.byteswap()
    return values


def read_track(data: bytes, trak: Atom) -> Track | None:
    mdhd, hdlr = find(data, trak, b"mdia", b"mdhd"), find(data, trak, b"mdia", b"hdlr")
    stbl = find(data, trak, b"mdia", b"minf", b"stbl")
    if not (mdhd and hdlr and stbl):
        return None
    table = {a.kind: a for a in atoms(data, stbl.start, stbl.end)}
    offsets = table.get(b"stco") or table.get(b"co64")
    if not offsets or not {b"stsc", b"stsz", b"stts"} <= table.keys():
        return None

    def count(a: Atom, skip: int = 4) -> int:
        return struct.unpack_from(">I", data, a.start + skip)[0]

    scale = struct.unpack_from(">I", data, mdhd.start + (20 if data[mdhd.start] == 1 else 12))[0]
    chunks = list(numbers(data, offsets.start + 8, count(offsets), offsets.end, "I" if offsets.kind == b"stco" else "Q"))

    stsz = table[b"stsz"]
    same, total = count(stsz), count(stsz, 8)
    stts = table[b"stts"]
    runs = numbers(data, stts.start + 8, 2 * count(stts), stts.end)
    if total > MAX_INDEX // 4 or sum(runs[::2]) > MAX_INDEX // 4:
        raise NotReadable("damaged index")
    sizes = array("I", [same]) * total if same else numbers(data, stsz.start + 12, total, stsz.end)
    times, now = array("Q"), 0
    for n, step in zip(runs[::2], runs[1::2]):
        times.extend(range(now, now + n * step, step) if step else [now] * n)
        now += n * step

    stsc = table[b"stsc"]
    rules = numbers(data, stsc.start + 8, 3 * count(stsc), stsc.end)
    counts: list[int] = []
    firsts = list(rules[::3]) + [len(chunks) + 1]
    for k, per_chunk in enumerate(rules[1::3]):
        counts += [per_chunk] * min(firsts[k + 1] - firsts[k], len(chunks) - len(counts))
    return Track(data[hdlr.start + 8:hdlr.start + 12].decode("latin-1"), scale or 1, chunks, counts, sizes, times)


def read_index(path: Path) -> tuple[bytes, bool]:
    """The index (moov) of a file, and whether it comes before the sound and picture"""
    with path.open("rb") as f:
        top = top_level(f, path.stat().st_size)
        kinds = [t[0] for t in top]
        if b"moof" in kinds:
            raise NotReadable("fragmented (made for streaming already)")
        if b"moov" not in kinds or b"mdat" not in kinds:
            raise NotReadable("not an MP4 or MOV file")
        _, start, _, size = top[kinds.index(b"moov")]
        if size > MAX_INDEX:
            raise NotReadable("index too large")
        f.seek(start)
        return f.read(size), kinds.index(b"moov") < kinds.index(b"mdat")


def tracks(index: bytes) -> list[Track]:
    moov = next(atoms(index, 0, len(index)))
    return [t for a in atoms(index, moov.start, moov.end) if a.kind == b"trak" and (t := read_track(index, a))]


def largest_gap(video: Track, sound: Track) -> int:
    """For each picture, the distance to the sound that starts next. Pictures outside the sound's time are skipped."""
    heard = list(sound.samples())
    if not heard:
        return 0
    times = [t for t, _ in heard]
    gap = 0
    for when, position in video.samples():
        if times[0] <= when <= times[-1]:
            gap = max(gap, abs(position - heard[bisect_left(times, when)][1]))
    return gap


def inspect(path: Path) -> Report:
    try:
        index, first = read_index(path)
        found = tracks(index)
    except (struct.error, IndexError, StopIteration) as e:
        raise NotReadable("damaged index") from e
    video = next((t for t in found if t.kind == "vide"), None)
    sound = next((t for t in found if t.kind == "soun"), None)
    if video is None:
        raise NotReadable("no picture")
    return Report(largest_gap(video, sound) if sound else 0, max(video.sizes, default=0), first, sound is not None)
