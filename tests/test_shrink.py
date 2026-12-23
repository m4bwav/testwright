# harvestwright: why-programs-fail-a-guide-to Zeller, Why Programs Fail (2nd ed.), chapters 5 and 13 tier - 2026-12-22
import io
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import shrink  # noqa: E402
import tw  # noqa: E402

PY = '"%s"' % sys.executable
# Crashes with a KeyError when two far apart parts of the document are both there, with a TypeError when "size" is gone.
APP = """import json, sys
d = json.load(open(sys.argv[1], encoding="utf-8-sig"))
half = d.get("size") / 2
def show(marks):
    for m in marks:
        if m.get("type") == "bar":
            return {}[m["type"]]
if d.get("theme", {}).get("dark"):
    show(d.get("marks", []))
"""


def call(*args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = tw.main(["shrink", *map(str, args)])
    return code, out.getvalue(), err.getvalue()


class Folder(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True) if sys.version_info > (3, 10) else tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name).resolve()

    def file(self, name, text):
        p = self.dir / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
        return p


class Method(unittest.TestCase):
    def test_what_is_left_of_a_list_is_needed_and_found_in_few_runs(self):
        for need in ({3, 17}, {0}, {39}, {5, 6, 7}, set(), set(range(0, 40, 9))):
            runs = []
            got = shrink.ddmin(list(range(40)), lambda xs: runs.append(xs) or need <= set(xs))
            self.assertEqual(got, sorted(need))
            self.assertLess(len(runs), 100)

    def test_a_tree_keeps_only_what_the_failure_needs(self):
        doc = {"a": [1, {"b": "long text here", "c": [3, 4]}], "d": {"e": {"f": 7, "g": [True, None]}}, "h": 2.5}

        def fails(d):
            return "text" in json.dumps(d) and '"g"' in json.dumps(d)
        got = shrink.shrink_json(doc, fails)
        self.assertTrue(fails(got))
        self.assertEqual(json.dumps(got), '{"a": "text", "d": {"g": []}}')
        self.assertEqual(doc["h"], 2.5)     # the original is not changed on the way

    def test_a_line_brings_its_block_along(self):
        text = "if on:\n  b\n\n  c\nelse:\n  d\n\ne {\n  f\n}\n<g>\n  h\n</g>\n  i\nj\n"
        self.assertEqual(["".join(b) for b in shrink._blocks(text.splitlines(True))],
                         ["if on:\n  b\n\n  c\nelse:\n  d\n\n", "e {\n  f\n}\n", "<g>\n  h\n</g>\n  i\n", "j\n"])
        self.assertEqual(shrink._inside(["  if on:\n", "      b\n", "        c\n", "  else:\n", "\n", "      d\n"]), ["  b\n", "    c\n", "  d\n"])

    def test_source_code_is_cut_by_blocks_in_few_runs(self):
        code = "import os\n\n\n" + "".join("class C%d():\n    x = %d\n\n%s\n\n" % (i, i, "".join(
            "    def f%d(self, n):\n        for i in range(n):\n            if i > (%d):\n                return i\n        else:\n            n = 1\n        return n\n\n" % (j, j)
            for j in range(12))) for i in range(12))
        place = "            if i > (7):\n                return i\n        else:\n"
        at = code.index(place, len(code) // 2) + len(place)
        code, tried = code[:at] + "            bad = [n, 1]\n" + code[at:], []

        def fails(t):
            tried.append(t)
            try:
                compile(t, "x", "exec")
            except SyntaxError:
                return False
            return "bad = [" in t
        left = "".join(shrink.shrink_blocks(code.splitlines(True), lambda ls: fails("".join(ls))))
        self.assertEqual(left, "bad = [n, 1]\n")
        self.assertLess(len(set(tried)), 40)         # by lines alone it takes 43, and the class stays around it
        tried.clear()
        self.assertEqual(shrink.shrink_text(code, fails), ("bad = []", "character"))
        self.assertLess(len(set(tried)), 75)         # down to the last character: 56 runs, and 96 when the blocks are left out

    def test_a_block_whose_first_line_is_needed_is_cut_inside(self):
        text = "a {\n  b {\n    c\n    BAD\n  }\n  d\n}\ne\n"
        left = "".join(shrink.shrink_blocks(text.splitlines(True), lambda ls: "a {" in "".join(ls) and "BAD" in "".join(ls) and "".join(ls).count("{") == "".join(ls).count("}")))
        self.assertEqual(left, "a {\n  BAD\n}\n")

    def test_the_same_failure_is_the_same_kind_at_the_same_place(self):
        python = 'Traceback (most recent call last):\n  File "a.py", line 9, in <module>\n    f()\n  File "b.py", line 3, in f\n    x\nKeyError: \'k\'\n'
        self.assertEqual(shrink.signature(1, python), (1, "KeyError", "b.py 3", "KeyError: 'k'"))
        self.assertEqual(shrink.signature(1, python, "func"), (1, "KeyError", "b.py f", "KeyError: 'k'"))
        self.assertEqual(shrink.signature(1, '  File "c.py", line 2\n    x = = 1\n        ^\nSyntaxError: invalid syntax\n')[:3], (1, "SyntaxError", "c.py 2"))
        short = "tests/t.py:4: in test_a\n    f(0)\nsrc/m.py:8: in f\n    return 1 / n\nE   ZeroDivisionError: division by zero\n"
        self.assertEqual(shrink.signature(1, short, "func"), (1, "ZeroDivisionError", "src/m.py f", "E   ZeroDivisionError: division by zero\n"))
        self.assertEqual(shrink.signature(1, "t.py:2: in test_b\n    assert a == b\nE   assert <A 0x1f2e> == 2\nE    +  where\n1 failed\n", "func")[1:],
                         ("", "t.py test_b", "E   assert <A 0x> == 2\nE    +  where\n"))
        for path in ("my tests/t \u00fc.py", "C:/a b/t.py"):
            blank = path + ":4: in test_a\n    f(0)\nE   ValueError: a blank, see x y.py:7: here\n1 failed in 0.06s\n"
            self.assertEqual(shrink.signature(1, blank)[:3], (1, "ValueError", path + " 4"))
        node = "/x/a.js:2\n  y.z\n\nTypeError: no z\n    at one (/x/a.js:2:5)\n    at two (/x/b.js:7:1)\n"
        self.assertEqual(shrink.signature(1, node), (1, "TypeError", "/x/a.js 2", "TypeError: no z"))
        module = "node:internal/run_main:107\n    triggerUncaughtException(\n    ^\n\nAssertionError [ERR_ASSERTION]: 1 == 2\n    at file:///x/a.mjs:2:8\n"
        self.assertEqual(shrink.signature(1, module)[:3], (1, "AssertionError", "file:///x/a.mjs 2"))
        net = "Unhandled exception. System.FormatException: bad\n   at App.Parse(String s) in /x/P.cs:line 12\n   at App.Main()\n"
        self.assertEqual(shrink.signature(-1, net)[:3], (-1, "System.FormatException", "/x/P.cs 12"))
        self.assertEqual(shrink.signature(-1, net.replace(" in /x/P.cs:line 12", ""))[:3], (-1, "System.FormatException", "App.Parse"))
        java = 'Exception in thread "main" java.lang.IllegalStateException: no\n\tat a.B.run(B.java:14)\n\tat a.B.main(B.java:3)\n'
        self.assertEqual(shrink.signature(1, java)[:3], (1, "java.lang.IllegalStateException", "a.B.run"))

    def test_without_a_trace_the_first_error_line_tells_failures_apart(self):
        a = "src/a.ts(3,7): error TS2322: Type 'string' is not assignable to type 'number'.\nFound 1 error in src/a.ts:3\n"
        b = "src/a.ts(9,1): error TS2304: Cannot find name 'foo'.\nFound 1 error in src/a.ts:9\n"
        self.assertNotEqual(shrink.signature(1, a)[:3], shrink.signature(1, b)[:3])
        self.assertEqual(shrink.signature(1, a)[:3], shrink.signature(1, a.replace("3,7", "5,2").replace("ts:3", "ts:5"))[:3])
        self.assertEqual(shrink.signature(3, "reading\n2 of 7 done\n"), (3, "", "# of # done", "2 of 7 done"))
        self.assertEqual(shrink.signature(3, ""), (3, "", "", ""))
        for a, b in (("1 failed in 0.06s", "1 failed in 12.1s"), ("1 failed in 0.98s", "1 failed in 2s"), ("FAIL x 12ms", "FAIL x 9ms"), ("took 1,204.5 s", "took 3 s")):
            self.assertEqual(shrink.signature(1, "F\n" + a)[:3], shrink.signature(1, "F\n" + b)[:3])       # how long it ran is no part of a failure
        for a, b in (("exit E404", "exit E500"), ("in 3s", "in 3 steps")):
            self.assertNotEqual(shrink.signature(1, a)[:3], shrink.signature(1, b)[:3])


class Input(Folder):
    def shrink(self, name, text, app=APP, *more):
        f, out = self.file(name, text), self.dir / "small"
        code, said, err = call(f, "--cmd", "%s %s {}" % (PY, self.file("app.py", app)), "--out", out, *more)
        return code, said + err, out.read_bytes() if out.exists() else None

    def test_two_far_apart_parts_are_kept_and_other_crashes_refused(self):
        doc = {"title": "x" * 300, "size": 12, "theme": {"dark": True, "font": "a"}, "data": list(range(200)),
               "marks": [{"type": "line"}, {"type": "bar", "w": 3}, {"type": "dot"}]}
        code, said, small = self.shrink("a.json", json.dumps(doc))
        self.assertEqual((code, json.loads(small)), (0, {"size": 0, "theme": {"dark": True}, "marks": [{"type": "bar"}]}))
        self.assertIn("no single value can go", said)
        self.assertRegex(said, r"held on to: exit 1, KeyError at .*app\.py 7")
        self.assertRegex(said, r"\d+ smaller versions failed in another way")      # no "size": a TypeError

    def test_lines_then_words_then_characters(self):
        app = "import sys\nt = open(sys.argv[1], encoding='utf-8').read()\nif '<b>' in t and t.count('*') % 2: raise ValueError(t)\n"
        text = "".join("line %d of the page\n" % i for i in range(300)) + "see <b>this</b> now\n" + "more\n" * 40 + "a * b\n"
        code, said, small = self.shrink("page.md", text, app)
        self.assertEqual((code, sorted(small.decode())), (0, sorted("<b>*")))
        self.assertIn("no single character can go", said)

    def test_a_program_that_hangs(self):
        app = "import sys, time\nwhile 'loop' in open(sys.argv[1]).read(): time.sleep(9)\n"
        code, said, small = self.shrink("a.txt", "one\nloop\n", app, "--timeout", "1.5", "--unit", "text", "--max-runs", "5")
        self.assertEqual((code, small), (0, b"loop\n"))
        self.assertIn("no end within --timeout", said)
        self.assertIn("stopped at --max-runs: more could go", said)

    def test_match_holds_on_to_one_message(self):
        app = "import sys\nt = open(sys.argv[1]).read()\nprint('lost a tag' if 'x' in t else 'lost all' if 'y' in t else 'same')\n"
        code, said, small = self.shrink("a.txt", "abc x\nabc y\n", app, "--match", "^lost a tag$")
        self.assertEqual((code, small), (0, b"x"))

    def test_a_new_message_at_the_same_place_is_named(self):
        app = "import json, sys\nd = json.load(open(sys.argv[1]))\nprint(d['a'] * d['b']['c'])\n"
        text = '{"a": 1, "b": {"x": 2}, "z": 3}'
        code, said, small = self.shrink("a.json", text, app)
        self.assertEqual((code, json.loads(small)), (0, {}))        # the same line, but now it is 'a' that is missing
        self.assertIn("its message was:    KeyError: 'c'\nand it is now:      KeyError: 'a'\n", said)
        code, said, small = self.shrink("a.json", text, app, "--match", "KeyError: 'c'")
        self.assertEqual((code, json.loads(small)), (0, {"a": 0, "b": {}}))
        self.assertNotIn("message", said)
        app = "import sys\nfor n, x in enumerate(open(sys.argv[1]), 1):\n    if '?' in x: raise ValueError('line %d is odd' % n)\n"
        code, said, small = self.shrink("a.txt", "a\nb\nc ?\n", app)
        self.assertEqual((code, small, "message" in said), (0, b"?", False))        # another line number is no other failure

    @unittest.skipUnless(os.name == "nt", "only Windows refuses to remove a folder that a program stands in")
    def test_what_was_ended_is_gone_when_run_returns(self):
        child = "import subprocess, sys, time\nfor _ in range(3):\n    subprocess.Popen([sys.executable, '-c', 'x = bytearray(100000000); import time; time.sleep(60)'])\ntime.sleep(60)\n"
        (self.dir / "child.py").write_text(child, encoding="utf-8")

        def once(i):
            folder = self.dir / f"stands-{i}"
            folder.mkdir()
            code = shrink.run(f'"{sys.executable}" ../child.py', folder, 1.5)[1]
            folder.rmdir()
            return code
        with ThreadPoolExecutor(6) as several:                        # one at a time it hardly ever shows
            self.assertEqual(list(several.map(once, range(18))), ["timeout"] * 18)

    def test_a_server_that_the_program_leaves_behind(self):
        # It has the output open and holds a port: each run would wait for it, or fail in another way
        with socket.create_server(("127.0.0.1", 0)) as s:
            port = s.getsockname()[1]
        self.file("server.py", "import socket, time\ns = socket.create_server(('127.0.0.1', %d))\nprint('up', flush=True)\ntime.sleep(60)\n" % port)
        app = ("import socket, subprocess, sys\ntry:\n    socket.create_server(('127.0.0.1', %d)).close()\nexcept OSError:\n    sys.exit('error: address in use')\n"
               "subprocess.Popen([sys.executable, %r], stdout=subprocess.PIPE).stdout.readline()\nif 'b' in open(sys.argv[1]).read(): sys.exit('error: bad')\n"
               % (port, str(self.dir / "server.py")))
        t = time.monotonic()
        code, said, small = self.shrink("a.txt", "a\nb\nc\n", app)
        self.assertEqual((code, small), (0, b"b"), said)
        self.assertLess(time.monotonic() - t, 45)

    def test_what_ends_the_processes_is_there_before_they_start(self):
        # Made after the start, it misses the child that cmd.exe has by then, and that one lives on
        beat, leash = self.dir / "beat.txt", shrink.leash

        def slow():
            time.sleep(.5)
            return leash()
        self.file("beat.py", "import time\nfor _ in range(600):\n    open(%r, 'a').write('x')\n    time.sleep(.05)\n" % str(beat))
        self.file("start.py", "import os, subprocess, sys, time\nsubprocess.Popen([sys.executable, %r])\nwhile not os.path.exists(%r): time.sleep(.01)\n"
                  % (str(self.dir / "beat.py"), str(beat)))
        with mock.patch.object(shrink, "leash", slow):
            self.assertEqual(shrink.run('%s "%s"' % (PY, self.dir / "start.py"), self.dir, 60), ("", 0))
        time.sleep(.5)
        size = beat.stat().st_size
        time.sleep(.5)
        self.assertEqual(beat.stat().st_size, size)

    def test_encodings_and_names(self):
        app = "import sys\nif b'\\xe9' in open(sys.argv[1], 'rb').read(): sys.exit('error: bad byte')\n"
        for name in ("latin 1.txt", "a&b.txt", "a^b.txt", "it's.txt", "50%PATH%.txt"):      # cmd.exe cuts an unquoted name at the &
            self.assertEqual(self.shrink(name, b"abc\ncaf\xe9\nx\n", app)[2], b"\xe9", name)
        code, out, err = call(self.dir / "latin 1.txt", "--cmd", '%s %s "{}"' % (PY, self.dir / "app.py"), "--out", self.dir / "small")
        self.assertEqual((code, (self.dir / "small").read_bytes()), (0, b"\xe9"), err)
        app = "import sys\nif 'z' in open(sys.argv[1], encoding='utf-16').read(): sys.exit('error: z')\n"
        self.assertEqual(self.shrink("wide.txt", "abc\nxyz\n".encode("utf-16"), app)[2].decode("utf-16"), "z")
        code, said, small = self.shrink("bom.json", b"\xef\xbb\xbf" + json.dumps({"size": None, "x": 1}).encode())
        self.assertEqual((code, json.loads(small)), (0, {}))
        self.assertIn("no single value can go", said)

    def test_an_empty_file_can_be_the_answer(self):
        for name, text in (("a.txt", "abc\n"), ("a.json", '{"a": [1, 2]}'), ("none.txt", "")):
            code, said, small = self.shrink(name, text, "raise SystemExit('always')\n")
            self.assertEqual((code, small), (0, b""))
            self.assertIn("in %d runs" % (3 if text else 2), said)
            self.assertIn("an empty file fails the same way, so the input is not to blame, or the command is wrong. It says: always", said)
        code, said, err = call(self.dir / "a.json", "--cmd", "nosuchprogram {}", "--out", self.dir / "small", "--json")
        self.assertIn("nosuchprogram", json.loads(said)["note"])
        self.assertNotIn("an empty file", self.shrink("b.json", '{"size": 0, "x": 1, "theme": {"dark": 1}, "marks": [{"type": "bar"}]}')[1])

    def test_a_json_file_that_fails_for_how_it_is_written_is_cut_as_text(self):
        app = "import sys\nif '\\t' in open(sys.argv[1]).read(): sys.exit('error: a tab')\n"
        code, said, small = self.shrink("a.json", '{"a": 1,\n\t"b": 2}', app)
        self.assertEqual((code, small), (0, b"\t"))

    def test_what_it_refuses(self):
        f = self.file("a.json", '{"size": 1}')
        app = "%s %s {}" % (PY, self.file("app.py", APP))
        odd = "%s %s {}" % (PY, self.file("odd.py", "import uuid\nraise SystemExit('error ' + uuid.uuid4().hex)\n"))
        for args, why in (([f, "--cmd", app], "does not fail"), ([f, "--cmd", odd], "changes from run to run"),
                          ([f, "--cmd", app, "--out", f], "would overwrite"), ([f, "--cmd", app, "--max-runs", 0], "--max-runs must be above 0"),
                          ([f, "--cmd", app, "--timeout", -1], "--timeout must be above 0"), ([f, "--cmd", app, "--match", "("], "shrink: "),
                          ([f, "--cmd", "app.py"], "give FILE"), (["--cmd", app], "give FILE"), ([f, "--diff", "HEAD", "--cmd", app], "give FILE"),
                          ([self.dir / "no.json", "--cmd", app], "no.json"),
                          ([self.file("b.txt", "x"), "--unit", "json", "--cmd", app], "is not JSON"),
                          (["--diff", "HEAD", "--dir", self.dir, "--cmd", app], "not a git repository")):
            code, out, err = call(*args)
            self.assertEqual((code, out), (2, ""), args)
            self.assertIn(why, err)
        self.assertEqual(f.read_text(), '{"size": 1}')

    def test_the_best_so_far_is_on_disk_after_every_step(self):
        kept = []
        probe = shrink.Probe(lambda data, limit: ("", int(b"x" in data)), None, 1000, 60, keep=kept.append)
        self.assertTrue(probe.start(b"abcxdef"))
        self.assertEqual(probe.timeout, 10)     # a cut that hangs costs ten seconds here, not the whole --timeout
        shrink.shrink_text("abcxdef", lambda t: probe(t.encode()))
        self.assertEqual((kept[-1], probe.best), (b"x", b"x"))
        self.assertEqual(sorted(kept, key=len, reverse=True), kept)


class Change(Folder):
    def setUp(self):
        super().setUp()
        self.git("init", "-q")
        self.git("config", "core.autocrlf", "false")

    def git(self, *args):
        env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        return subprocess.run(["git", "-C", str(self.dir), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                              check=True, capture_output=True, env=env).stdout.decode("utf-8")

    def commit(self, files):
        for name, text in files.items():
            if text is None:
                (self.dir / name).unlink()
            else:
                self.file(name, text)
        self.git("add", "-A", "-f")
        self.git("commit", "-q", "-m", "c")

    def shrink(self, *args, cmd="check.py"):
        code, out, err = call("--dir", self.dir, "--cmd", "%s %s" % (PY, cmd), "--json", *args)
        self.assertEqual(self.git("worktree", "list").count("\n"), 1)      # nothing of ours is left behind
        return json.loads(out) if code == 0 else (code, err)

    def test_one_hunk_of_many_and_the_user_files_stay(self):
        body = "".join("def f%d(n):\n    return n + %d\n\n\n\n\n\n" % (i, i) for i in range(12))
        check = "import app, lib, sys\nassert app.f7(1) == 8, 'f7'\nassert lib.f3(1) == 4\n"
        self.commit({"app.py": body, "lib.py": body, "check.py": check})
        worse = body.replace("n + 7", "n - 7").replace("n + 1\n", "n + 1  # one\n").replace("n + 11", "11 + n").replace("n + 4", "4 + n")
        self.commit({"app.py": worse, "lib.py": body.replace("n + 3", "3 + n"), "new.txt": "x\n"})
        self.file("app.py", worse + "# not committed\n")
        got = self.shrink("--diff", "HEAD~1", "HEAD", "--out", self.dir / "cause.patch")
        self.assertEqual((got["before"], got["after"], got["files"], got["minimal"]), (6, 1, 3, True))
        self.assertIn("-    return n + 7\n+    return n - 7", got["result"])
        self.assertIn("AssertionError at", got["failure"])
        self.assertEqual((got["causes"], got["without_them"]), (1, "passes"))
        self.assertTrue((self.dir / "app.py").read_text().endswith("# not committed\n"))
        self.git("stash")
        self.git("checkout", "-q", "HEAD~1")
        self.git("apply", "cause.patch")        # the patch it wrote is the change
        self.assertIn("n - 7", (self.dir / "app.py").read_text())

    def test_hunks_that_need_each_other_and_files_that_come_and_go(self):
        self.commit({"app.py": "from old import size\n\n\n\n\n\n\n\nprint(size(3))\n", "old.py": "def size(n):\n    return n\n", "note.txt": "a\n",
                     "check.py": "import app\n"})
        self.commit({"app.py": "from new import size\n\n\n\n\n\n\n\nprint(size(3))  # shown\n", "old.py": None, "note.txt": "b\n",
                     "new.py": "def size(n):\n    return n / 0\n"})
        got = self.shrink("--diff", "HEAD~1", "HEAD")
        self.assertEqual((got["before"], got["after"]), (5, 2))
        self.assertIn("ZeroDivisionError at", got["failure"])
        self.assertIn("+from new import size", got["result"])
        self.assertIn("+    return n / 0", got["result"])
        self.assertGreater(got["other_failures"], 0)        # no module named new

    def test_a_hunk_goes_where_it_was_made_and_not_where_it_fits(self):
        block = "[part]\na = 1\nb = 1\nc = 1\nvalue = 1\nd = 1\ne = 1\nf = 1\n"
        check = "t = open('conf').read().split('[part]')[1:]\nassert 'value = 2' not in t[3]\n"
        self.commit({"conf": block * 6, "check.py": check})
        lines = ["# %d\n" % i for i in range(16)] + (block * 6).splitlines(True)
        lines[16 + 8 * 3 + 4] = "value = 2\n"
        self.commit({"conf": "".join(lines)})
        # The second hunk fits in every part. Without the new lines on top it still belongs in the fourth.
        got = self.shrink("--diff", "HEAD~1", "HEAD")
        self.assertEqual((got["before"], got["after"]), (2, 1))
        self.assertIn("@@ -26,7 +42,7 @@", got["result"])
        self.assertIn(b"@@ -26,7 +26,7 @@", shrink.patch([("conf", "h\n", got["result"].split("\n", 1)[1])]))

    def test_setup_files_stay_through_every_run(self):
        self.commit({"app.py": "x = 1\n", "conf.txt": "slow\n", "check.py": "import app\nassert open('conf.txt').read() == 'quick\\n'\n"
                     "assert open('made/a.txt').read() == 'a'\nassert app.x == 1, 'x is off'\n"})
        self.commit({"app.py": "x = 2\n", "other.txt": "1\n"})
        away = tempfile.TemporaryDirectory()
        self.addCleanup(away.cleanup)
        setup = Path(away.name) / "setup.py"
        setup.write_text("import os\nos.mkdir('made')\nopen('made/a.txt', 'w').write('a')\nopen('conf.txt', 'w', newline='').write('quick\\n')\n")
        self.assertIn("fails too", self.shrink("--diff", "HEAD~1", "HEAD")[1])
        got = self.shrink("--diff", "HEAD~1", "HEAD", "--setup", "%s %s" % (PY, setup))
        self.assertEqual((got["after"], "+x = 2" in got["result"]), (1, True))
        self.assertIn("setup command failed", self.shrink("--diff", "HEAD~1", "HEAD", "--setup", "exit 3")[1])

    def test_a_new_check_can_come_along_and_is_not_blamed(self):
        self.commit({"app.py": "x = 1\n", "t/old.py": "import app\n"})
        self.commit({"app.py": "x = 2\n", "a.txt": "1\n", "t/old.py": "import app  # still\n", "t/new/check.py": "import app\nassert app.x == 1\n"})
        cmd = "%s -c \"import sys; sys.path.insert(0, '.'); exec(open('t/new/check.py').read())\"" % PY
        self.assertIn("HEAD~1 fails too", call("--dir", self.dir, "--diff", "HEAD~1", "--cmd", cmd)[2])
        for take in ("git checkout -q %s -- t", "git restore -q --source %s t"):
            code, out, err = call("--dir", self.dir, "--diff", "HEAD~1", "--cmd", cmd, "--setup", take % self.git("rev-parse", "HEAD").strip())
            self.assertEqual((code, err), (0, ""))
            self.assertIn("1 of 2 hunks (2 files)", out)
            self.assertIn("+x = 2", out)

    def test_two_causes_that_hide_each_other_are_both_named(self):
        self.commit({"a.py": "x = 1\n", "b.py": "y = 1\n", "c.py": "z = 1\n", "check.py": "import a, b, c\nassert a.x + b.y == 2, 'off'\n"})
        self.commit({"a.py": "x = 5\n", "b.py": "y = 7\n", "c.py": "z = 2\n"})
        code, out, err = call("--dir", self.dir, "--cmd", "%s check.py" % PY, "--diff", "HEAD~1", "--out", self.dir / "both.patch")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("2 of 3 hunks (3 files)", out)
        self.assertIn("the rest of the change passes without them", out)
        self.assertIn("cause 1 of 2, enough by itself\nb.py\n", out)
        self.assertIn("cause 2 of 2, enough by itself\na.py\n", out)
        self.git("apply", "-R", "both.patch")       # taking both out of the change cures it
        self.assertEqual([(self.dir / n).read_text() for n in ("a.py", "b.py", "c.py")], ["x = 1\n", "y = 1\n", "z = 2\n"])

    def test_what_the_rest_of_the_change_does_without_the_cause(self):
        self.commit({"a.py": "x = 1\n", "b.py": "y = 1\n", "check.py": "import a, b\nassert b.y\nassert a.x == 1\n"})
        self.commit({"a.py": "x, w = 5, 1\n", "b.py": "import a\ny = a.w\n"})
        got = self.shrink("--diff", "HEAD~1")
        self.assertEqual((got["after"], got["without_them"]), (1, "fails in another way"))      # b needs the new a

    def test_the_message_tells_two_mistakes_in_one_function_apart(self):
        old = "TOP = 9\n\n\n\n\n\n\n\n\ndef show(n):\n    return '%d of %d' % (n, TOP)\n"
        new = old.replace("9", "10").replace("%d of", "%d/")
        for clock, causes in (("''", 1), ("str(time.time())", 2)):      # with a time in the text only kind and place count
            self.commit({"app.py": old, "check.py": "import app, time\nassert app.show(3) == '3 of 9', app.show(3) + %s\n" % clock})
            self.commit({"app.py": new})
            got = self.shrink("--diff", "HEAD~1", "--out", self.dir / "all.patch")
            self.assertEqual((got["after"], got["causes"], "AssertionError: 3/ 10" in got["failure"]), (2, causes, causes == 1))
            self.assertEqual(re.findall(rb"(?m)^@@ -(\d+)", (self.dir / "all.patch").read_bytes()), [b"1", b"8"])    # in file order

    def test_files_that_stay_as_they_are(self):
        self.commit({"app.py": "x = 1\n", "t/check.py": "import sys\nsys.path.insert(0, '.')\nimport app\nassert app.x == 1\n", "b.txt": "1\n"})
        self.commit({"app.py": "x = 2\n", "t/check.py": "import sys\nsys.path.insert(0, '.')\nimport app\nassert app.x == 2\n", "b.txt": "2\n"})
        self.assertIn("does not fail", self.shrink("--diff", "HEAD~1", cmd="t/check.py")[1])        # the test was changed along
        for keep in ("t", "t/", "t/check.py"):
            got = self.shrink("--diff", "HEAD~1", "--keep", keep, cmd="t/check.py")
            self.assertEqual((got["before"], got["after"], "+x = 2" in got["result"]), (2, 1, True))

    def test_a_change_that_cannot_be_applied_is_named(self):
        self.commit({"app.py": "x = 1\n"})
        self.commit({"app.py": "x = 2\n"})
        with mock.patch.object(shrink, "patch", lambda parts: b"nonsense"):
            self.assertIn("the whole change cannot be applied on HEAD~1: error:", self.shrink("--diff", "HEAD~1", cmd="-c pass")[1])

    def test_settings_of_the_user_do_not_get_in_the_way(self):
        self.commit({"größe.py": "x = 1\n", "sub/check.py": "import sys\nsys.path.insert(0, '..')\nimport größe\nassert größe.x == 1\n", ".gitignore": "*.log\n",
                     "b.txt": "1\n2\n3\n4\n5\n"})
        self.commit({"größe.py": "x = 2\n", "run.log": "forced in\n", "b.txt": "1\n2\n9\n4\n5\n"})
        for name, value in (("diff.noprefix", "true"), ("diff.mnemonicPrefix", "true"), ("diff.context", "0"), ("core.autocrlf", "true"),
                            ("core.quotepath", "true"), ("diff.renames", "copies")):
            self.git("config", name, value)
        hook = self.file(".git/hooks/post-checkout", "#!/bin/sh\necho x >> '%s'\n" % (self.dir / "hook.txt").as_posix())
        hook.chmod(0o755)
        code, out, err = call("--dir", self.dir / "sub", "--cmd", "%s check.py" % PY, "--diff", "HEAD~1", "HEAD")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("1 of 3 hunks (3 files)", out)
        self.assertIn("größe.py\n@@ -1 +1 @@\n-x = 1\n+x = 2\n", out)
        self.assertFalse((self.dir / "hook.txt").exists())

    def test_what_it_refuses(self):
        self.commit({"app.py": "x = 1\n", "check.py": "import app\nassert app.x == 1\n"})
        self.commit({"app.py": "x = 1.0\n"})
        self.assertIn("no difference", self.shrink("--diff", "HEAD")[1])
        self.assertIn("does not fail on top of HEAD~1", self.shrink("--diff", "HEAD~1")[1])
        self.assertIn("nowhere", self.shrink("--diff", "nowhere")[1])
        self.commit({"app.py": "x = 3\n"})
        got = self.shrink("--diff", "HEAD~1", "--out", self.dir / "all.patch")      # one hunk: nothing to cut, still written
        self.assertEqual((got["before"], got["after"], b"+x = 3" in (self.dir / "all.patch").read_bytes()), (1, 1, True))
        self.commit({"app.py": "x = 4\n", "b.txt": "1\n"})
        self.assertIn("HEAD~1 fails too", self.shrink("--diff", "HEAD~1")[1])
        self.assertIn("nosuchprogram", call("--dir", self.dir, "--cmd", "nosuchprogram", "--diff", "HEAD~1")[2])
        self.assertIn("give FILE", self.shrink("--diff", "HEAD~2", "HEAD~1", "HEAD")[1])
        code, out, err = call("--dir", self.dir, "--cmd", "%s check.py" % PY, "--diff", "HEAD~2", "--max-runs", "1")
        self.assertIn("stopped at --max-runs: more could go", out)

    def test_a_linked_folder_keeps_its_files(self):
        self.commit({"app.py": "x = 1\n", "check.py": "import app\nassert app.x == 1\n", ".gitignore": "node_modules\n"})
        self.commit({"app.py": "x = 2\n"})
        far = tempfile.TemporaryDirectory()
        self.addCleanup(far.cleanup)
        keep = Path(far.name) / "keep.txt"
        keep.write_text("keep")
        link = "mklink /J node_modules \"%s\"" % far.name if os.name == "nt" else "ln -s '%s' node_modules" % far.name
        got = self.shrink("--diff", "HEAD~1", "--setup", link)
        self.assertEqual((got["after"], keep.read_text()), (1, "keep"))


if __name__ == "__main__":
    unittest.main()
