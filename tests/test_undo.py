# harvestwright: thermalctl https://github.com/ashishpatel26/thermalctl tier - 2026-12-22
"""tw.py oldfail keeps a copy on disk, so a killed run cannot lose the fix."""
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import tw  # noqa: E402
import undo  # noqa: E402

FIX, OLD = b"fixed\r\n", b"bug\n"
NEW = bytes(range(256))


def run(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = tw.main(list(argv))
    return code, out.getvalue()


class Undo(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name).resolve() / "\u017c\u00f3\u0142\u0107-\u65e5"  # Windows code pages lack these
        self.d.mkdir()
        self.git("init", "-q")
        self.a, self.new = self.d / "a.txt", self.d / "new.bin"
        self.a.write_bytes(OLD)
        self.git("add", "-A")
        self.git("commit", "-qm", "bug")
        self.a.write_bytes(FIX)
        self.new.write_bytes(NEW)

    def git(self, *a):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.autocrlf=false", *a],
                       cwd=self.d, check=True, capture_output=True)

    def restore(self):
        return run("oldfail", "--restore", "--dir", str(self.d))

    def swapped(self):
        """The state a killed run leaves behind."""
        mine = undo.save(self.d, {self.a: (FIX, OLD), self.new: (NEW, None)})
        self.a.write_bytes(OLD)
        self.new.unlink()
        return mine

    def both(self):
        return [p.read_bytes() if p.exists() else None for p in (self.a, self.new)]

    def oldfail(self, code):
        return run("oldfail", "a.txt", "new.bin", "--dir", str(self.d), "--cmd", f'"{sys.executable}" -c "{code}"')

    def test_killed_run_is_refused_then_restored(self):
        code = ("import os, sys; sys.path.insert(0, sys.argv.pop(1)); import tw\n"  # _exit: no finally block runs, as in a kill
                "tw._run_cmd = lambda *a: os._exit(9) if b'bug' in open('a.txt', 'rb').read() else (0, [], '')\n"
                "tw.main(sys.argv[1:])")
        r = subprocess.run([sys.executable, "-c", code, str(ROOT / "scripts"), "oldfail", "a.txt", "new.bin", "--cmd", "x"], cwd=self.d)
        self.assertEqual(r.returncode, 9)
        self.assertEqual(self.both(), [OLD, None])
        code, out = self.oldfail("pass")
        self.assertEqual(code, 2)
        self.assertIn("--restore", out)  # so the dead run no longer holds the lock
        self.assertEqual(self.restore()[0], 0)
        self.assertEqual(self.both(), [FIX, NEW])
        self.assertFalse(undo.folder(self.d).exists())

    def test_a_file_edited_since_is_left_alone(self):
        self.swapped()
        self.a.write_bytes(b"my newer edit")
        code, out = self.restore()
        self.assertEqual((code, self.both()), (1, [b"my newer edit", NEW]))
        saved = undo.folder(self.d) / "0.now"
        self.assertIn(str(saved), out)
        self.assertEqual(saved.read_bytes(), FIX)

    def test_mtime_and_mode_come_back(self):
        os.chmod(self.new, 0o755)
        before = [(p.stat().st_mtime_ns, p.stat().st_mode) for p in (self.a, self.new)]
        self.swapped()
        self.assertEqual(undo.put_back(undo.folder(self.d)), ([str(self.a), str(self.new)], []))
        self.assertEqual([(p.stat().st_mtime_ns, p.stat().st_mode) for p in (self.a, self.new)], before)

    def test_a_normal_run_leaves_no_copy_even_when_the_test_rewrites_the_file(self):
        code, out = self.oldfail("open('a.txt', 'ab').write(b'x')")
        self.assertIn("NOT PROVEN", out)
        self.assertEqual(self.both(), [FIX, NEW])
        self.assertFalse(undo.folder(self.d).exists())

    def test_nothing_is_swapped_when_the_copy_cannot_be_written(self):
        with mock.patch.object(undo, "_write", side_effect=OSError("disk full")):
            self.assertEqual(self.oldfail("pass")[0], 2)
        self.assertEqual(self.both(), [FIX, NEW])
        self.assertEqual([p.name for p in (self.d / ".git").glob(undo.NAME + "*")], [undo.NAME + ".lock"])

    def test_a_file_that_cannot_be_written_keeps_the_copy(self):
        mine = self.swapped()
        with mock.patch.object(Path, "write_bytes", side_effect=PermissionError("locked")):
            done, left = undo.put_back(undo.folder(self.d), mine)
        self.assertEqual((done, len(left)), ([], 2))
        self.assertEqual(self.restore()[0], 0)
        self.assertEqual(self.both(), [FIX, NEW])

    def test_a_second_run_waits_its_turn_from_before_it_reads_a_file(self):
        with undo.lock(self.d), mock.patch.object(tw, "oldfail") as body:
            for argv in (["a.txt", "--cmd", "x"], ["--restore"]):
                code, out = run("oldfail", *argv, "--dir", str(self.d))
                self.assertEqual(code, 2)
                self.assertIn("another oldfail is running", out)
            body.assert_not_called()
        self.assertEqual(self.oldfail("pass")[0], 1)  # free again
        self.assertEqual(self.both(), [FIX, NEW])

    def test_a_kill_during_the_clean_up_loses_nothing(self):
        self.swapped()

        def killed(path, **kw):
            if Path(path).exists():
                (Path(path) / "0.now").unlink()
                raise KeyboardInterrupt
        with mock.patch.object(undo.shutil, "rmtree", killed), self.assertRaises(KeyboardInterrupt):
            undo.put_back(undo.folder(self.d))
        self.assertEqual(self.both(), [FIX, NEW])
        self.assertEqual(self.restore(), (0, "nothing to put back\n"))
        self.assertEqual(self.both(), [FIX, NEW])
        self.oldfail("pass")
        self.assertEqual([p.name for p in (self.d / ".git").glob(undo.NAME + "-*")], [])

    def test_a_damaged_list_touches_nothing_and_keeps_the_copy(self):
        self.swapped()
        home = undo.folder(self.d)
        good = (home / "files.json").read_text()
        for bad in ("[]", "[{}]", "{}", "[1]", "null", "", good):
            (home / "files.json").write_text(bad)
            if bad == good:
                (home / "0.now").unlink()
            code, out = self.restore()
            self.assertEqual((code, self.both()), (2, [OLD, None]), bad)
            self.assertIn("damaged", out)
            self.assertEqual((home / "1.now").read_bytes(), NEW)

    def test_names_outside_the_locale(self):
        tree = self.d.parent / "tree"  # its Git folder is under the main repository's name
        self.git("worktree", "add", "-q", str(tree))
        f = tree / (self.d.name + ".txt")
        f.write_bytes(FIX)
        undo.save(tree, {f: (FIX, None)})
        f.unlink()
        r = subprocess.run([sys.executable, str(ROOT / "scripts/tw.py"), "oldfail", "--restore", "--dir", str(tree)],
                           capture_output=True, env={**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"})
        self.assertEqual((r.returncode, f.read_bytes()), (0, FIX), r.stderr)

    def test_a_file_of_a_nested_worktree_is_refused(self):
        self.git("worktree", "add", "-q", "w")
        (self.d / "w/a.txt").write_bytes(FIX)
        code, out = run("oldfail", "a.txt", "w/a.txt", "--dir", str(self.d), "--cmd", "echo x > ran")
        self.assertEqual((code, (self.d / "w/a.txt").read_bytes(), (self.d / "ran").exists()), (2, FIX, False))
        self.assertIn("another working tree", out)

    def test_a_live_run_restores_from_memory_when_the_copy_goes(self):
        for name in ("", "/0.now", "/files.json"):
            code, _ = self.oldfail(f"import os, shutil; p = '.git/{undo.NAME}{name}'; "
                                   "os.path.exists(p) and (shutil.rmtree if os.path.isdir(p) else os.remove)(p)")
            self.assertEqual((code, self.both()), (1, [FIX, NEW]), name)
            self.assertEqual(self.restore(), (0, "nothing to put back\n"))

    def test_usage(self):
        self.assertEqual(self.restore(), (0, "nothing to put back\n"))
        for argv in (["--restore", "a.txt"], ["a.txt"], ["--cmd", "x"]):
            self.assertEqual(run("oldfail", *argv, "--dir", str(self.d))[0], 2)


if __name__ == "__main__":
    unittest.main()
