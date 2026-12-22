# harvestwright: ishandutta2007-awesome-claude-skills https://github.com/ishandutta2007/Awesome-Claude-Skills tier - 2026-12-16
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import tw  # noqa: E402
import weight  # noqa: E402


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = tw.main(list(argv))
    return code, out.getvalue() + err.getvalue()


def write(root, rel, lines):
    p = Path(root, rel)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("x\n" * lines, encoding="utf-8")


def git(root, *args):
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


def repo(root):
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.email", "t@t")
    git(root, "config", "user.name", "t")
    for rel, n in (("src/cart.py", 40), ("tests/test_cart.py", 30), ("tests/helpers.py", 6),
                   ("tests/fixtures/order.json", 4), ("README.md", 50)):
        write(root, rel, n)
    Path(root, ".gitignore").write_text("generated/\n", encoding="utf-8")
    write(root, "generated/test_big.py", 900)
    git(root, "add", ".")
    git(root, "commit", "-qm", "base")


class Classify(unittest.TestCase):
    def test_tests_support_implementation_and_uncounted(self):
        cases = {
            "tests/test_cart.py": "test", "pkg/cart_test.go": "test", "web/src/cart.spec.tsx": "test",
            "app/__tests__/cart.js": "test", "Cart.Tests/CartTests.cs": "test", "spec/cart_spec.rb": "test",
            "tests/helpers.py": "support", "tests/fixtures/order.json": "support", "conftest.py": "support",
            "src/__snapshots__/cart.test.ts.snap": "support", "pkg/testdata/in.txt": "support",
            "src/cart.py": "impl", "cmd/main.go": "impl", "src/latest.ts": "impl", "src/contest.py": "impl",
            "crates/core/tests/flow.rs": "test", "crates/core/tests/common/mod.rs": "support",
            "spec/support/helpers.rb": "support", "docs/specs/design.md": None, "specs/fixtures/in.json": "support",
            "README.md": None, "package.json": None, "node_modules/x/x.test.js": None, "vendor/a/a_test.go": None,
        }
        for rel, want in cases.items():
            self.assertEqual(weight.classify(rel), want, rel)

    def test_line_count_handles_a_missing_final_newline_and_skips_binaries(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "a.py").write_bytes(b"one\ntwo\nthree")
            Path(d, "b.py").write_bytes(b"")
            Path(d, "c.py").write_bytes(b"\x89PNG\0\0\n\n")
            self.assertEqual(weight.count_lines(Path(d, "a.py")), 3)
            self.assertEqual(weight.count_lines(Path(d, "b.py")), 0)
            self.assertIsNone(weight.count_lines(Path(d, "c.py")))
            self.assertIsNone(weight.count_lines(Path(d, "gone.py")))


class Share(unittest.TestCase):
    def test_counts_only_what_git_tracks(self):
        with tempfile.TemporaryDirectory() as d:
            repo(d)
            code, out = run("weight", d, "--json")
            rep = json.loads(out)
            self.assertEqual(code, 0)
            self.assertTrue(rep["tracked_by_git"])
            self.assertEqual(rep["test"], {"lines": 30, "files": 1})
            self.assertEqual(rep["support"], {"lines": 10, "files": 2})
            self.assertEqual(rep["implementation"], {"lines": 40, "files": 1})
            self.assertEqual(rep["share_pct"], 50.0)
            self.assertEqual(rep["flags"], [])  # exactly half is not over half
            self.assertEqual(rep["heaviest"][0], {"file": "tests/test_cart.py", "kind": "test", "lines": 30})

    def test_flag_when_tests_outweigh_code_and_exit_stays_zero(self):
        with tempfile.TemporaryDirectory() as d:
            repo(d)
            write(d, "tests/test_more.py", 25)
            git(d, "add", ".")
            code, out = run("weight", d)
            self.assertEqual(code, 0)
            self.assertIn("61.9% of counted lines", out)
            self.assertIn("FLAG share", out)
            code, out = run("weight", d, "--share", "70")
            self.assertNotIn("FLAG", out)

    def test_folder_outside_git_is_walked_and_said_so(self):
        with tempfile.TemporaryDirectory() as d:
            sub = Path(d, "tests-are-here")  # the folder's own name must not make everything a test
            write(sub, "src/a.py", 10)
            write(sub, "tests/test_a.py", 5)
            write(sub, "node_modules/x/x.test.js", 99)
            rep = weight.measure(sub)
            if rep["tracked_by_git"]:
                self.skipTest("the temporary folder sits inside a git repository")
            self.assertEqual((rep["test"]["lines"], rep["implementation"]["lines"]), (5, 10))
            code, out = run("weight", str(sub))
            self.assertIn("not a git repository", out)

    def test_rust_inline_tests_are_named_as_a_floor(self):
        with tempfile.TemporaryDirectory() as d:
            git(d, "init", "-q")
            Path(d, "src").mkdir()
            Path(d, "src", "lib.rs").write_text("pub fn a() {}\n#[cfg(test)]\nmod tests {}\n", encoding="utf-8")
            Path(d, "src", "main.rs").write_text("fn main() {}\n", encoding="utf-8")
            git(d, "add", ".")
            code, out = run("weight", d)
            self.assertIn("note: 1 implementation file(s) hold inline tests", out)
            rep = json.loads(run("weight", d, "--json")[1])
            self.assertEqual((rep["implementation"], rep["inline_test_files"]), ({"lines": 4, "files": 2}, 1))

    def test_empty_folder_and_missing_folder(self):
        with tempfile.TemporaryDirectory() as d:
            git(d, "init", "-q")
            code, out = run("weight", d)
            self.assertEqual(code, 0)
            self.assertIn("no source or test files counted", out)
            self.assertEqual(run("weight", str(Path(d, "nope")))[0], 2)


class Budget(unittest.TestCase):
    def test_net_test_lines_since_base_with_working_and_untracked_files(self):
        with tempfile.TemporaryDirectory() as d:
            repo(d)
            git(d, "checkout", "-qb", "change")
            write(d, "src/cart.py", 55)             # implementation +15
            write(d, "tests/test_cart.py", 20)      # tests -10, committed
            git(d, "commit", "-qam", "edit")
            write(d, "tests/test_refund.py", 70)    # untracked: +70
            write(d, "tests/helpers.py", 16)        # working tree: +10
            write(d, "generated/test_big.py", 950)  # ignored: not counted
            code, out = run("weight", d, "--base", "main", "--cap", "60", "--json")
            ch = json.loads(out)["change"]
            self.assertEqual(code, 0)
            self.assertEqual((ch["tests_added"], ch["tests_removed"], ch["tests_net"]), (80, 10, 70))
            self.assertEqual((ch["implementation_added"], ch["implementation_removed"]), (15, 0))
            self.assertEqual(json.loads(out)["flags"], ["budget"])
            code, out = run("weight", d, "--base", "main")  # default cap 400
            self.assertIn("net +70 (cap 400)", out)
            self.assertNotIn("FLAG budget", out)

    def test_deleting_tests_offsets_new_ones(self):
        with tempfile.TemporaryDirectory() as d:
            repo(d)
            write(d, "tests/test_new.py", 500)
            git(d, "rm", "-q", "tests/test_cart.py")
            code, out = run("weight", d, "--base", "main", "--cap", "469")
            self.assertIn("+500 -30, net +470", out)
            self.assertIn("FLAG budget", out)
            code, out = run("weight", d, "--base", "main", "--cap", "470")
            self.assertNotIn("FLAG budget", out)

    def test_subfolder_counts_only_its_own_changes_and_unknown_base_is_usage(self):
        with tempfile.TemporaryDirectory() as d:
            repo(d)
            write(d, "pkg/a/src/a.py", 10)
            write(d, "pkg/a/tests/test_a.py", 12)
            write(d, "tests/test_other.py", 300)
            git(d, "add", ".")
            code, out = run("weight", str(Path(d, "pkg", "a")), "--base", "main", "--json")
            rep = json.loads(out)
            self.assertEqual((rep["test"]["lines"], rep["implementation"]["lines"]), (12, 10))
            self.assertEqual(rep["change"]["tests_net"], 12)
            code, out = run("weight", d, "--base", "no-such-ref")  # a base git cannot resolve is a usage error
            self.assertEqual(code, 2)
            self.assertIn("no-such-ref", out)

    def test_base_that_looks_like_an_option_is_refused_and_quoted_names_are_counted(self):
        with tempfile.TemporaryDirectory() as d:
            repo(d)
            victim = Path(d, "README.md")
            before = victim.read_bytes()
            code, out = run("weight", d, "--base=--output=README.md")  # must never reach git as an option
            self.assertEqual(code, 2)
            self.assertEqual(victim.read_bytes(), before)
            # names git quotes in plain numstat output; Windows allows no double quote in a file name
            write(d, "tests/test_caf\u00e9 q.py" if os.name == "nt" else "tests/test_caf\u00e9 \"q\".py", 25)
            git(d, "add", ".")
            code, out = run("weight", d, "--base", "main", "--json")
            self.assertEqual(json.loads(out)["change"]["tests_net"], 25)
