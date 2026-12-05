# harvestwright: acs-root-cause-tracing https://github.com/obra/superpowers/tree/main/skills/systematic-debugging tier - 2026-12-04
import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import polluter  # noqa: E402
import tw  # noqa: E402

PY = f'"{sys.executable}"'
# Each "test" is a tiny script; the runner runs every file given, in order, and fails on the first failure.
RUNNER = "import os,sys,runpy\nos.path.exists('state.flag') and os.remove('state.flag')\nfor f in sys.argv[1:]:\n    runpy.run_path(f)\n"


def make_suite(d, n, polluter_at, creator_at=None):
    names = []
    for i in range(1, n + 1):
        body = "x = 1\n"
        if i == polluter_at:
            body = "open('state.flag','w').write('dirty')\n"
        if i == creator_at:
            body += "import os\nos.makedirs('.git', exist_ok=True)\n"
        name = f"t{i}.py"
        (Path(d) / name).write_text(body)
        names.append(name)
    (Path(d) / "victim.py").write_text("import os\nassert not os.path.exists('state.flag')\n")
    (Path(d) / "runner.py").write_text(RUNNER)
    return names, PY + " runner.py {}"


class Polluter(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def cli(self, *args):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = tw.main(["polluter", *args, "--dir", self.d])
        return code, buf.getvalue()

    def cmd_with_reset(self):
        # runner.py resets the shared state at the start of every run
        return PY + " runner.py {}"

    def test_exists_names_creator(self):
        names, _ = make_suite(self.d, 8, polluter_at=3, creator_at=5)
        code, out = self.cli(*names, "--cmd", PY + " runner.py {}", "--exists", ".git")
        self.assertEqual(code, 1)
        self.assertIn("t5.py", out)

    def test_exists_clean(self):
        names, _ = make_suite(self.d, 8, polluter_at=3)
        code, out = self.cli(*names, "--cmd", PY + " runner.py {}", "--exists", ".git")
        self.assertEqual(code, 0)
        self.assertIn("CLEAN", out)

    def test_exists_present_before_is_usage_error(self):
        names, _ = make_suite(self.d, 8, polluter_at=3)
        os.makedirs(os.path.join(self.d, ".git"))
        code, _ = self.cli(*names, "--cmd", PY + " runner.py {}", "--exists", ".git")
        self.assertEqual(code, 2)

    def test_victim_found_in_log_runs(self):
        names, _ = make_suite(self.d, 8, polluter_at=3)
        status, culprits, runs = polluter.find_victim(names + ["victim.py"], self.cmd_with_reset(), "victim.py", self.d)
        self.assertEqual((status, culprits), ("found", ["t3.py"]))
        self.assertLessEqual(runs, 2 + 3 + 1)  # victim alone, full list, log2(8) halvings, one check

    def test_victim_cli_exit_1(self):
        names, _ = make_suite(self.d, 8, polluter_at=3)
        code, out = self.cli(*names, "victim.py", "--cmd", self.cmd_with_reset(), "--victim", "victim.py")
        self.assertEqual(code, 1)
        self.assertIn("t3.py", out)

    def test_victim_clean(self):
        names, _ = make_suite(self.d, 8, polluter_at=99)
        code, out = self.cli(*names, "--cmd", self.cmd_with_reset(), "--victim", "victim.py")
        self.assertEqual(code, 0)

    def test_victim_fails_alone(self):
        names, _ = make_suite(self.d, 8, polluter_at=3)
        (Path(self.d) / "victim.py").write_text("assert False\n")
        code, out = self.cli(*names, "--cmd", self.cmd_with_reset(), "--victim", "victim.py")
        self.assertEqual(code, 2)
        self.assertIn("ALONE", out)

    def test_usage_needs_placeholder_and_one_mode(self):
        self.assertEqual(self.cli("t1.py", "--cmd", "pytest", "--victim", "v")[0], 2)
        self.assertEqual(self.cli("t1.py", "--cmd", "pytest {}", "--victim", "v", "--exists", "p")[0], 2)


if __name__ == "__main__":
    unittest.main()
