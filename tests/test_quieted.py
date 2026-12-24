# harvestwright: n8n-io-n8n https://github.com/n8n-io/n8n tier - 2026-12-23
"""tw.py quieted: a check that says less is told apart from a repaired finding."""
import contextlib
import io
import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import quieted  # noqa: E402
import tw  # noqa: E402


def run(*argv, stdin=b""):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out), mock.patch.object(sys, "stdin", mock.Mock(buffer=io.BytesIO(stdin))):
        return tw.main(["quieted", *argv]), out.getvalue()


def kinds(path, new, old=(), whole=None, fresh=False):
    """The kinds found when the lines `old` of a file become the lines `new`."""
    diff = "--- %s\n+++ b/%s\n@@ -1,%d +1,%d @@\n" % ("/dev/null" if fresh else "a/" + path, path, len(old), len(new)) + "".join("-%s\n" % t for t in old) + "".join("+%s\n" % t for t in new)
    return [(r[0], r[3]) for r in quieted.find(quieted.read_diff(diff), lambda p: whole)]


class Words(unittest.TestCase):
    def test_directives(self):
        for path, line in (("a.py", "import x  # noqa: F401"), ("a.py", "x = f()  # type: ignore[arg-type]"), ("a.py", "if x:  # pragma: no cover"), ("a.py", "x = 1  # why  # noqa"),
                           ("a.ts", "// eslint-disable-next-line no-console"), ("a.ts", "  // @ts-ignore"), ("src/a.ts", "// @ts-expect-error old types"), ("a.tsx", "{/* eslint-disable-next-line */}"),
                           ("a.go", "x := f() //nolint:errcheck"), ("a.go", "return m[0] // #nosec G602"), ("a.rb", "def x # rubocop:disable Metrics/AbcSize"), ("a.sh", "# shellcheck disable=SC2086"),
                           ("a.rs", "#[allow(dead_code)]"), ("A.cs", "#pragma warning disable CA1069 // same value"), ("A.java", '@SuppressWarnings("unchecked")'), ("tests/test_a.py", '@pytest.mark.filterwarnings("ignore::Old")'), ("a.cpp", "int x = 1;  // NOLINT(runtime/int)")):
            self.assertEqual([k for k, _ in kinds(path, [line])], ["directive"], line)

    def test_talk_about_a_directive(self):
        for path, line in (("a.py", "# a `type: ignore` is recorded for each line"), ("a.py", "# the noqa above hides this"), ("a.py", 'S = "x  # noqa"'), ("README.md", "x = 1  # noqa"), ("package-lock.json", "// eslint-disable"),
                           ("tests/data/cases/a.py", "x = 1  # noqa"), ("a.ts", "const nolint = 1"), ("a.yml", "run: golangci-lint --nolint"), ("tests/a.test.ts", "// @ts-expect-error wrong type"), ("test-dts/store.test-d.ts", "// @ts-expect-error"), ("lib/a.rb", "@skip = value"), ("dist/a.js", "// eslint-disable"), ("a.test.js", "it('x', async ({ skip }) => {"), ("a.ts", "// do not write it.only( here")):
            self.assertEqual(kinds(path, [line]), [], line)

    def test_skipped_tests(self):
        for path, line in (("tests/test_a.py", "@pytest.mark.skip"), ("tests/test_a.py", "    @unittest.expectedFailure"), ("a.test.ts", "it.skip('adds', () => {"), ("a.test.ts", "describe.only('all', () => {"),
                           ("a.test.js", "xit('adds', () => {"), ("ATests.cs", '[Theory(Skip = "later")]'), ("a_test.go", "\tt.Skip(\"flaky\")"), ("a.rs", "#[ignore]"), ("a.rs", "#[cfg_attr(not(slow), ignore)]"),
                           ("test/a_test.rb", '      skip "later"'), ("test/a.js", "    this.skip()"), ("a.test.js", "test('ipv6', { skip: !hasIPv6 }, async t => {")):
            self.assertEqual([k for k, _ in kinds(path, [line])], ["skipped test"], line)

    def test_a_condition_on_a_new_test_takes_nothing_away(self):
        new = ["@pytest.mark.skipif(WINDOWS, reason='signals')", "def test_new():", "    pass"]
        self.assertEqual(kinds("tests/test_a.py", new, whole=new), [])
        self.assertEqual(kinds("tests/test_a.py", new[:1], whole=new), [("skipped test", "pytest.mark.skipif")])     # the test was there
        body = ["def test_new():", "    if WINDOWS:", "        pytest.skip('signals')"]
        self.assertEqual(kinds("tests/test_a.py", body, whole=body), [])
        self.assertEqual(kinds("tests/test_a.py", ["pytest.importorskip('x')"], fresh=True), [])
        self.assertEqual(kinds("tests/test_a.py", ["@pytest.mark.skip", *new[1:]], whole=["@pytest.mark.skip", *new[1:]]), [("skipped test", "pytest.mark.skip")])

    def test_a_list_of_lints_in_rust(self):
        whole = ["#![allow(", "    clippy::a, // why", "    // and this", "    dead_code,", ")]", "enum A {", "    B,", "}"]
        for line, want in ((2, [("directive", "clippy::a, // why")]), (4, [("directive", "dead_code,")]), (7, [])):
            self.assertEqual(kinds("src/lib.rs", [""] * (line - 1) + whole[line - 1:line], whole=whole), want, line)
        self.assertEqual(kinds("src/lib.rs", whole[:5], ["#![allow(clippy::a)]"], whole=whole), [("directive", "dead_code,")])

    def test_what_was_there_before(self):
        self.assertEqual(kinds("a.py", ["y = g(1)  # noqa: E501"], ["y = f(1)  # noqa: E501"]), [])
        self.assertEqual(kinds("a.py", ["    y = f(1)  # noqa"], ["y = f(1)  # noqa"]), [])
        self.assertEqual(kinds("a.py", ["y = f(1)  # noqa"], ["y = f(1)  # noqa: E501"]), [("directive", "noqa")])

    def test_commands(self):
        ci = ".github/workflows/ci.yml"
        for line in ("      - run: npm run lint || true", "        continue-on-error: true", "      - run: pytest -q || echo failed", "      - run: git commit --no-verify"):
            self.assertEqual([k for k, _ in kinds(ci, [line])], ["command"], line)
        for line in ("      - run: git checkout x || true", "      # - run: npm test || true", "      - run: rm -f latest.log || true", '      - run: echo "as in continue-on-error: true"'):
            self.assertEqual(kinds(ci, [line]), [], line)
        self.assertEqual(kinds(ci, ["      # - run: npm test"], ["      - run: npm test"]) + kinds(ci, ["# on: [push]"], ["on: [push]"]), [("commented out", "")] * 2)
        self.assertEqual(kinds("tests/test_a.py", ["# def test_a():", "#     assert f() == 1"], ["def test_a():", "    assert f() == 1"]), [("commented out", "")])
        self.assertEqual(kinds("a.py", ["# x = f()"], ["x = f()"]) + kinds(".github/a.yml", ["#", "# why"], [""]), [])
        self.assertEqual(kinds("package.json", ['    "lint": "eslint .",'], ['    "lint": "eslint . --max-warnings 0",']), [("command", "without --max-warnings 0")])
        self.assertEqual(kinds("package.json", ['    "lint": "eslint src --max-warnings 0",'], ['    "lint": "eslint . --max-warnings 0",']), [])


class Input(unittest.TestCase):
    def test_a_repository(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d).resolve() / "J\u00f6rg \u65e5"
            (d / "sub").mkdir(parents=True)

            def git(*a):
                subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *a], cwd=d, check=True, capture_output=True)
            git("init", "-q")
            (d / "a.py").write_bytes(b"import os\r\nx = 1\r\n")
            git("add", "-A"); git("commit", "-qm", "one")
            self.assertEqual(run("--dir", str(d))[0], 0)
            (d / "a.py").write_bytes(b"import os  # noqa: F401\r\nx = 1\r\n")
            (d / "\u017c \u00f3.py").write_bytes(b"import re  # noqa\n")
            (d / "b.bin").write_bytes(b"\0\1# noqa\n")
            code, out = run("--dir", str(d / "sub"), "--json")
            self.assertEqual((code, [(r["path"], r["line"], r["what"]) for r in json.loads(out)["quieted"]]), (1, [("a.py", 1, "noqa: F401"), ("\u017c \u00f3.py", 1, "noqa")]))
            git("add", "-A"); git("commit", "-qm", "two")
            self.assertEqual((run("--dir", str(d))[0], run("--dir", str(d), "--base", "HEAD~1")[0]), (0, 1))
            self.assertEqual(run("--dir", str(d), "--base", "nowhere")[0], 2)

    def test_patches(self):
        patch = "diff --git a/a.py b/a.py\r\n--- a/a.py\r\n+++ b/a.py\r\n@@ -1 +1 @@\r\n-import os\r\n+import os  # noqa\r\n"
        for data in (patch.encode(), patch.encode("utf-16"), b"\xef\xbb\xbf" + patch.encode()):
            code, out = run("-", stdin=data)
            self.assertEqual(code, 1, out)
            self.assertIn("a.py:1", out)
        self.assertEqual(run("-")[0], 0)
        for argv, data in ((["-"], b"hello\n"), (["-", "--base", "HEAD"], b""), (["-", "--top", "0"], b""), (["/no/such.patch"], b"")):
            self.assertEqual(run(*argv, stdin=data)[0], 2, argv)

    def test_a_broken_patch(self):
        text = "--- a/a.py\n+++ b/a.py\n@@ -1,99 +1,99 @@\n+x = 1\ndiff --git a/b.py b/b.py\n--- a/b.py\n+++ \"b/\\303\\274.py\"\n@@ -0,0 +7 @@\n+y = 1  # noqa\n\\ No newline at end of file\n"
        self.assertEqual([r[:3] for r in quieted.find(quieted.read_diff(text))], [("directive", "\u00fc.py", 7)])
        for text in ("@@ -1 +1 @@\n+# noqa", "--- \n+++ \n@@ -1 +1 @@\n+# noqa", "+++ \"\n@@ -1 +999999999 @@\n+# noqa", "@@ -" + "9" * 5000 + " +1 @@"):
            quieted.find(quieted.read_diff(text))

    def test_long_input(self):
        for path in (".github/a.yml", "tests/a.test.ts", ".eslintrc", "eslint-suppressions.json", "pyproject.toml", "tests/" * 500 + "a.py"):
            for piece in ("#", "/", "*", "-", " ", "# type: ignore[", "[Fact(", "lint ", "@Suppress", "a.", "'", "rules: {", "count: 1 ", "[ruff "):
                start = time.process_time()
                kinds(path, [(piece * 65000)[:65000]] + [piece + str(i) for i in range(400)], [piece + str(-i) for i in range(400)])
                self.assertLess(time.process_time() - start, 2, (path[:30], piece))


if __name__ == "__main__":
    unittest.main()
