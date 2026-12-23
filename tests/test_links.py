"""A command of the user links real folders into the temporary worktree. The clean-up takes the links and leaves the folders.
Every folder a link points to is made here, inside a temporary folder."""
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import shrink  # noqa: E402
import tw  # noqa: E402

PY = '"%s"' % sys.executable
FILES = ["a.txt", "b.txt", "sub/c.txt"]
WINDOWS = os.name == "nt"
# where the link stands, seen from the worktree; git ignores the folder "ignored"
PLACES = {"top": "linked", "deep": "x/y/z/linked", "ignored": "ignored/linked", "chain": "chain"}


def link(kind, place, target):
    place.parent.mkdir(parents=True, exist_ok=True)
    if kind == "junction":
        subprocess.run('mklink /J "%s" "%s"' % (place, target), shell=True, check=True, capture_output=True)
    else:
        os.symlink(target, place, target_is_directory=target.is_dir())


class Linked(unittest.TestCase):
    kind = None

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name).resolve()
        self.repo, self.tmp, self.real = self.dir / "repo", self.dir / "tmp", {}
        self.repo.mkdir()
        self.tmp.mkdir()
        there = mock.patch.object(tempfile, "tempdir", str(self.tmp))       # the commands make their folders here
        there.start()
        self.addCleanup(there.stop)
        if self.kind == "symlink":
            try:
                link("symlink", self.dir / "try", self.repo)
            except OSError as e:
                self.skipTest("the system does not allow symbolic links: %s" % e)
        self.git("init", "-q", "-b", "main")
        self.git("config", "core.autocrlf", "false")
        for x in (1, 2):
            for name, text in (("app.py", "x = %d\n" % x), ("check.py", "import app\nassert app.x == 1\n"), (".gitignore", "ignored\n__pycache__\n")):
                (self.repo / name).write_bytes(text.encode())
            self.git("add", ".")
            self.git("commit", "-q", "-m", "c%d" % x)

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                              check=True, capture_output=True).stdout.decode("utf-8")

    def folder(self, name):
        """A real folder with files in it"""
        for f in FILES:
            (self.dir / name / f).parent.mkdir(parents=True, exist_ok=True)
            (self.dir / name / f).write_text(f)
        self.real[name] = self.dir / name
        return self.real[name]

    def setup(self, then=""):
        """A --setup that makes a link of every sort in the folder it runs in, unless it is there"""
        for name in PLACES:
            self.folder(name)
        link(self.kind, self.real["chain"] / "inner", self.folder("behind"))        # a linked folder that itself holds a link
        links = {PLACES[name]: str(self.real[name]) for name in PLACES}
        script = self.dir / "setup.py"
        script.write_text("import sys\nfrom pathlib import Path\nsys.path.insert(0, %r)\nfrom test_links import link\n"
                          "for place, target in %r.items():\n    if not Path(place).exists():\n        link(%r, Path(place), Path(target))\n%s\n"
                          % (str(HERE), links, self.kind, then), encoding="utf-8")
        return "%s \"%s\"" % (PY, script)

    def call(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = tw.main([args[0], "--dir", str(self.repo), *args[1:]])
        return code, out.getvalue(), err.getvalue()

    def whole(self, gone=True):
        """Every real folder still holds its files, and nothing of ours is left behind"""
        for name, folder in self.real.items():
            with self.subTest(link=name):
                self.assertEqual([f for f in FILES if (folder / f).is_file()], FILES)
        if gone:
            self.assertEqual(list(self.tmp.iterdir()), [])
            self.assertEqual(self.git("worktree", "list").count("\n"), 1)


class Commands:
    CHECK = PY + " check.py"

    def test_shrink(self):
        code, out, err = self.call("shrink", "--diff", "HEAD~1", "--cmd", self.CHECK, "--setup", self.setup())
        self.assertEqual((code, "+x = 2" in out), (0, True), err)
        self.whole()

    def test_bisect(self):
        code, out, err = self.call("bisect", "--cmd", self.CHECK, "--setup", self.setup())
        self.assertEqual((code, "  c2\n" in out), (0, True), err)
        self.whole()

    def test_perf(self):
        code, out, err = self.call("perf", "--cmd", PY + " app.py", "--base", "HEAD~1", "--max-runs", "6", "--setup", self.setup())
        self.assertIn("seconds", out, err)
        self.whole()

    def test_newfail(self):
        """It has no --setup, but its command can link as well"""
        code, out, err = self.call("newfail", "--cmd", self.setup() + " && " + self.CHECK, "--base", "HEAD~1")
        self.assertEqual((code, "NEW" in out), (1, True), err)
        self.whole()

    def each(self, setup, *more):
        """The three commands with a --setup, one after the other"""
        for args in (["shrink", "--diff", "HEAD~1"], ["bisect"], ["perf", "--base", "HEAD~1"]):
            with self.subTest(args[0]):
                yield [*args, "--cmd", self.CHECK, "--setup", setup, *more]
                self.whole()

    def test_a_setup_that_fails(self):
        for args in self.each(self.setup("sys.exit(3)")):
            self.assertEqual(self.call(*args)[0], 2)

    def test_a_setup_that_never_ends(self):
        for args in self.each(self.setup("print('linked', flush=True)\nimport time\ntime.sleep(99)"), "--timeout", "4"):
            code, _, err = self.call(*args)
            self.assertEqual((code, "linked" in err), (2, True), err)

    def test_stopped_by_hand(self):
        run = shrink.run

        def stopped(cmd, *args, **more):
            if cmd == self.CHECK:
                raise KeyboardInterrupt
            return run(cmd, *args, **more)
        for args in self.each(self.setup()):
            with mock.patch.object(shrink, "run", stopped), self.assertRaises(KeyboardInterrupt):
                self.call(*args)


@unittest.skipUnless(WINDOWS, "junctions are a thing of Windows")
class Junctions(Commands, Linked):
    kind = "junction"

    def left(self, name, instead):
        """The folder that the clean-up leaves behind when os.`name` refuses, and what it says"""
        args = ["shrink", "--diff", "HEAD~1", "--cmd", self.CHECK, "--setup", self.setup()]
        with mock.patch.object(shrink.os, name, instead):
            code, out, err = self.call(*args)
        self.assertEqual((code, "+x = 2" in out), (0, True), err)       # the answer is the same
        self.whole(gone=False)
        folder, = self.tmp.iterdir()
        self.assertIn("NOT DELETED: the temporary folder %s," % folder, err)
        self.assertTrue((folder / "tree/app.py").is_file())
        self.assertEqual(shrink.links_left(folder), [])
        return folder, err

    def test_a_link_that_cannot_be_taken_out(self):
        folder, err = self.left("rmdir", mock.Mock(side_effect=PermissionError(13, "Access is denied")))
        for place in PLACES.values():
            self.assertIn("  %s: Access is denied\n" % (folder / "tree" / place), err)

    def test_a_folder_that_cannot_be_looked_into(self):
        look = os.scandir

        def scandir(path):
            if str(path).endswith("ignored"):
                raise PermissionError(13, "Access is denied")
            return look(path)
        folder, err = self.left("scandir", scandir)
        self.assertIn("  %s: Access is denied\n" % (folder / "tree/ignored"), err)

    def test_long_paths_and_a_target_that_is_gone(self):
        import _winapi
        plain, far = self.folder("plain"), self.folder("far")
        deep = "\\\\?\\" + str(plain / ("d" * 100) / ("e" * 100) / ("f" * 100))
        os.makedirs(deep)
        self.addCleanup(shutil.rmtree, "\\\\?\\" + str(plain))
        link("junction", plain / "gone", self.dir / "nowhere")
        _winapi.CreateJunction(str(far), deep + "\\far")                 # mklink cannot make one there
        self.assertEqual(shrink.links_left(plain), [])
        self.assertEqual((os.listdir(deep), sorted(os.listdir(plain))), ([], ["a.txt", "b.txt", "d" * 100, "sub"]))
        self.whole(gone=False)


class SymbolicLinks(Commands, Linked):
    kind = "symlink"

    def test_a_linked_file(self):
        self.folder("far")
        tmp = self.tmp / "ours"
        tmp.mkdir()
        self.git("worktree", "add", "--detach", "-q", str(tmp / "tree"))
        link("symlink", tmp / "tree/a.txt", self.real["far"] / "a.txt")
        shrink.drop(tmp, tmp / "tree", self.repo)
        self.whole()


if __name__ == "__main__":
    unittest.main()
