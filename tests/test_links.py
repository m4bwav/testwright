"""A command of the user links real folders into the temporary worktree. Nothing is written or deleted through the links.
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
        self.history({"check.py": "import app\nassert app.x == 1\n", ".gitignore": "ignored\n__pycache__\n"}, {}, word="c")

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                              check=True, capture_output=True).stdout.decode("utf-8")

    def write(self, name, text):
        (self.repo / name).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / name).write_bytes(text.encode())

    def history(self, *steps, word="v"):
        """A version for each step, which says what is new in it (None: gone). app.py breaks in the middle: v2 of v0 to v3"""
        for i, step in enumerate(steps):
            for name, text in {**step, "app.py": "x = %d\n" % (1 + (i >= len(steps) // 2)), "n.txt": str(i)}.items():
                self.git("rm", "-r", "-q", name) if text is None else self.write(name, text)
            self.git("add", "-A")
            self.git("commit", "-q", "-m", "%s%d" % (word, i))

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
                self.assertEqual([(folder / f).read_text() if (folder / f).is_file() else None for f in FILES], FILES)      # each holds its name
        if gone:
            self.assertEqual(list(self.tmp.iterdir()), [])
            self.assertEqual(self.git("worktree", "list").count("\n"), 1)

    def right(self, answer, *args):
        """The command ends well, with `answer` in what it prints, and every real folder is whole. Gives what it says besides."""
        code, out, err = self.call(*args)
        self.whole()
        self.assertEqual((code, answer in out), (0, True), out + err)
        return err


class Commands:
    CHECK = PY + " check.py"

    def test_shrink(self):
        self.right("+x = 2", "shrink", "--diff", "HEAD~1", "--cmd", self.CHECK, "--setup", self.setup())

    def test_bisect(self):
        self.right("  c1\n", "bisect", "--cmd", self.CHECK, "--setup", self.setup())

    def test_perf(self):
        code, out, err = self.call("perf", "--cmd", PY + " app.py", "--base", "HEAD~1", "--max-runs", "6", "--setup", self.setup())
        self.assertIn("seconds", out, err)
        self.whole()

    def test_newfail(self):
        """It has no --setup, but its command can link as well"""
        code, out, err = self.call("newfail", "--cmd", self.setup() + " && " + self.CHECK, "--base", "HEAD~1")
        self.assertEqual((code, "NEW" in out), (1, True), err)
        self.whole()

    def each(self, setup, then):
        """then(arguments) for each of the three commands with a --setup"""
        for args in (["shrink", "--diff", "HEAD~1"], ["bisect"], ["perf", "--base", "HEAD~1"]):
            with self.subTest(args[0]):
                then([*args, "--cmd", self.CHECK, "--setup", setup])
                self.whole()

    def test_a_setup_that_fails(self):
        self.each(self.setup("sys.exit(3)"), lambda args: self.assertEqual(self.call(*args)[0], 2))

    def test_a_setup_that_never_ends(self):
        def cut_off(args):
            for seconds in ("4", "16", "64"):       # on a busy computer it takes a while until all links are there
                code, _, err = self.call(*args, "--timeout", seconds)
                self.assertEqual(code, 2, err)
                if "linked" in err:
                    return
            self.fail(err)
        self.each(self.setup("print('linked', flush=True)\nimport time\ntime.sleep(99)"), cut_off)

    def test_stopped_by_hand(self):
        run = shrink.run

        def stopped(cmd, *args, **more):
            if cmd == self.CHECK:
                raise KeyboardInterrupt
            return run(cmd, *args, **more)

        def interrupted(args):
            with mock.patch.object(shrink, "run", stopped), self.assertRaises(KeyboardInterrupt):
                self.call(*args)
        self.each(self.setup(), interrupted)


@unittest.skipUnless(WINDOWS, "junctions are a thing of Windows")
class Junctions(Commands, Linked):
    kind = "junction"

    MISSING, ALWAYS = 'if not exist vendor mklink /J vendor "%s"', '(if exist vendor (rmdir /s /q vendor 2>nul || del vendor)) & mklink /J vendor "%s"'

    def bisect(self, setup, *more, cmd=None, breaks="v2"):
        """`setup` links a new real folder, %s in it"""
        return self.right("  %s\n" % breaks, "bisect", "--cmd", cmd or self.CHECK, "--setup", setup % self.folder("real%d" % len(self.real)), *more)

    def test_a_folder_that_git_once_tracked(self):
        """bisect goes back to versions that have the folder themselves. Its setup links the real one where it is missing, or always."""
        self.history(*({"vendor/a.txt": "old %d" % i, "vendor/sub/c.txt": "old"} for i in range(5)), {"vendor": None}, {})
        self.assertIn("LINK NOT PUT BACK", self.bisect(self.MISSING, breaks="v3"))
        self.assertNotIn("NOT PUT BACK", self.bisect(self.ALWAYS, breaks="v3"))

    def test_a_file_that_git_once_tracked(self):
        """or a symbolic link, which is a small file on Windows"""
        self.history({"vendor": "../real"}, {}, {"vendor": None}, {})
        self.assertIn("LINK NOT PUT BACK", self.bisect(self.MISSING))
        self.bisect(self.ALWAYS)

    def test_the_folder_around_the_link_is_a_file_in_other_versions(self):
        for old, new in (({"tool": "a script"}, {"tool": None, "tool/run.py": ""}), ({"tool/run.py": ""}, {"tool/": None, "tool": "a script"})):
            self.git("reset", "-q", "--hard", ":/c1")
            self.history(old, {}, new, {})
            self.bisect('if exist tool\\run.py mklink /J tool\\node_modules "%s"')

    def test_files_that_come_along_do_not_go_through_the_link(self):
        self.history({".gitignore": "vendor\n"}, {}, {}, {})
        self.write("vendor/a.txt", "mine")
        self.bisect(self.ALWAYS, "--bring", "vendor/a.txt")

    def test_a_link_that_is_made_once_is_there_in_each_version(self):
        self.history({}, {}, {}, {})
        self.bisect('if not exist ignored (mkdir ignored & mklink /J ignored\\dep "%s")', cmd="dir ignored\\dep\\a.txt && " + self.CHECK)

    def test_a_change_that_adds_to_the_linked_folder(self):
        """shrink: git ignored vendor before the change, so its status does not tell that the setup made it"""
        self.history({".gitignore": "vendor\n"}, {".gitignore": "", "vendor/a.txt": "theirs", "vendor/sub/new.txt": "theirs"})
        self.right("1 of 3 hunks", "shrink", "--diff", "HEAD~1", "--cmd", self.CHECK, "--setup", 'mklink /J vendor "%s"' % self.folder("real"))
        self.assertFalse((self.real["real"] / "sub/new.txt").exists())

    def test_the_command_makes_the_link(self):
        """shrink: where the change adds a folder or an ignored file, where it takes a folder away, and elsewhere"""
        self.history({"old/a.txt": "theirs", "old/new.txt": "theirs", ".gitignore": "file"},
                     {"old": None, "vendor/a.txt": "theirs", "vendor/new.txt": "theirs", ".gitignore": "", "file": "theirs"})
        links = "".join('(if not exist %s mklink /J %s "%s") & ' % (name, name, self.folder(name)) for name in ("old", "vendor", "file"))
        self.right("1 of 8 hunks", "shrink", "--diff", "HEAD~1", "--cmd", links + 'mklink /J other "%s" && %s' % (self.folder("other"), self.CHECK))
        self.assertEqual([name for name in self.real if (self.real[name] / "new.txt").exists()], [])

    def test_a_refusal(self):
        """When a link cannot be moved, the command ends before git writes. What cannot be taken out in the end, or looked into, stays and is named."""
        no, look, setup = mock.Mock(side_effect=PermissionError(13, "Access is denied")), os.scandir, self.setup()
        diff = ["shrink", "--diff", "HEAD~1"]
        for name, instead, args, ends, stay in (("rename", no, ["bisect"], 2, []), ("rename", no, diff, 2, []), ("unlink", no, diff, 0, PLACES.values()),
                                                ("scandir", lambda path: no() if str(path).endswith("ignored") else look(path), ["bisect"], 2, ["ignored"])):
            with self.subTest(name, command=args[0]):
                with mock.patch.object(shrink.os, name, instead):
                    code, _, err = self.call(*args, "--cmd", self.CHECK, "--setup", setup)
                self.assertEqual((code, "that cannot be taken out: " in err), (ends, ends == 2), err)
                self.whole(gone=not stay)
                for folder in self.tmp.iterdir():
                    for line in ["NOT DELETED: the temporary folder %s," % folder, *("  %s: Access is denied" % (folder / "tree" / place) for place in stay)]:
                        self.assertIn(line, err)
                    self.assertEqual(shrink.each_link(folder, os.unlink), [])
                    shutil.rmtree(folder)

    def test_long_paths_and_a_target_that_is_gone(self):
        import _winapi
        plain, far = self.folder("plain"), self.folder("far")
        deep = "\\\\?\\" + str(plain / ("d" * 100) / ("e" * 100) / ("f" * 100))
        os.makedirs(deep)
        self.addCleanup(shutil.rmtree, "\\\\?\\" + str(plain))
        link("junction", plain / "gone", self.dir / "nowhere")
        _winapi.CreateJunction(str(far), deep + "\\far")                 # mklink cannot make one there
        self.assertEqual(shrink.each_link(plain, os.unlink), [])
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
