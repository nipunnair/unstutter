import hashlib
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

from unstutter import bench, demo
from unstutter.cli import main
from unstutter.fix import FixFailed, fingerprint, fix, run
from unstutter.layout import NotReadable, Report, inspect


def cli(*args: object) -> tuple[int, str]:
    out = StringIO()
    with redirect_stdout(out), redirect_stderr(out):
        return main([str(a) for a in args]), out.getvalue()


class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.folder = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.folder.name)
        cls.bad, cls.good = cls.dir / "in" / "bad.mp4", cls.dir / "good.mp4"
        cls.bad.parent.mkdir()
        demo.make(cls.bad, 25)
        fix(cls.bad, cls.good)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.folder.cleanup()

    def test_finds_the_problem_and_fixes_it(self) -> None:
        self.assertTrue(inspect(self.bad).scattered)
        self.assertFalse(inspect(self.good).scattered)
        self.assertTrue(inspect(self.good).index_first)

    def test_sound_and_picture_are_unchanged(self) -> None:
        self.assertIn("SHA256=", fingerprint(self.good))
        self.assertEqual(fingerprint(self.bad), fingerprint(self.good))

    def test_gap_agrees_with_ffprobe(self) -> None:
        rows = json.loads(run("ffprobe", "-v", "error", "-show_entries", "packet=codec_type,dts_time,pos", "-of", "json", str(self.bad)))["packets"]
        sound = sorted((float(r["dts_time"]), int(r["pos"])) for r in rows if r["codec_type"] == "audio")
        gaps = []
        for r in rows:
            if r["codec_type"] == "video":
                later = [p for t, p in sound if t >= float(r["dts_time"])]
                gaps += [abs(int(r["pos"]) - later[0])] if later else []
        self.assertAlmostEqual(max(gaps), inspect(self.bad).gap, delta=max(gaps) * 0.05)

    def test_player_needs_fewer_requests(self) -> None:
        before, after = bench.play(self.bad), bench.play(self.good)
        self.assertGreater(before.requests, after.requests)
        self.assertLessEqual(after.requests, 2)

    def test_folder_run_leaves_originals_alone_and_can_repeat(self) -> None:
        digest, out = hashlib.sha256(self.bad.read_bytes()).digest(), self.dir / "out"
        self.assertIn("would fix", cli("fix", self.bad.parent, "--out", out, "--dry-run")[1])
        self.assertFalse(out.exists())
        self.assertEqual(cli("fix", self.bad.parent, "--out", out)[0], 0)
        self.assertIn("done before", cli("fix", self.bad.parent, "--out", out)[1])
        self.assertEqual([p.name for p in out.iterdir()], ["bad.mp4"])
        self.assertEqual(digest, hashlib.sha256(self.bad.read_bytes()).digest())

    def test_never_overwrites_the_original(self) -> None:
        with self.assertRaises(FixFailed):
            fix(self.bad, self.bad)

    def test_check_exit_codes(self) -> None:
        self.assertEqual(cli("check", self.bad)[0], 1)
        self.assertEqual(cli("check", self.good)[0], 0)

    def test_rotation_and_date_survive(self) -> None:
        turned, copy = self.dir / "turned.mov", self.dir / "copy.mov"
        run("ffmpeg", "-v", "error", "-display_rotation", "90", "-i", str(self.bad), "-c", "copy", "-metadata", "creation_time=2020-01-02T03:04:05Z", str(turned))
        fix(turned, copy)
        probe = ("ffprobe", "-v", "error", "-show_entries", "stream_side_data=rotation:format_tags=creation_time", "-of", "json")
        self.assertEqual(json.loads(run(*probe, str(turned))), json.loads(run(*probe, str(copy))))
        self.assertIn("rotation", run(*probe, str(copy)))

    def test_damaged_files_are_refused(self) -> None:
        data, broken = self.good.read_bytes(), self.dir / "broken.mp4"
        for content in (b"", b"hello world, not a video", data[:3000]):
            broken.write_bytes(content)
            with self.assertRaises(NotReadable):
                inspect(broken)
        broken.write_bytes(data)
        with broken.open("r+b", buffering=0) as f:
            for at in range(40, 6000, 7):  # any damage must end in an answer or a clear refusal
                f.seek(at)
                f.write(b"\xff\xff\xff\xff")
                try:
                    inspect(broken)
                except NotReadable:
                    pass
                f.seek(at)
                f.write(data[at:at + 4])

    def test_limit_grows_with_the_largest_picture(self) -> None:
        self.assertTrue(Report(600_000, 100_000, True, True).scattered)
        self.assertFalse(Report(600_000, 400_000, True, True).scattered)

    def test_no_sound(self) -> None:
        silent = self.dir / "silent.mp4"
        run("ffmpeg", "-v", "error", "-i", str(self.bad), "-an", "-c", "copy", str(silent))
        self.assertFalse(inspect(silent).scattered)


if __name__ == "__main__":
    unittest.main()
