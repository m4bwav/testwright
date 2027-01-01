# harvestwright: book gerard-meszaros-xunit-test-patterns-refactoring - 2027-01-01
import importlib.util
import io
import json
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
sys.path[:0] = [str(HERE.parent / "scripts"), str(HERE)]
import order  # noqa: E402
import tw  # noqa: E402

CMD = f'"{sys.executable}" -m pytest -q'
AGAIN, BACK, ALONE = "a second time in the same folder", "backwards", "its file alone"


class Halve(unittest.TestCase):
    def test_finds_one_or_all_that_are_needed(self):
        ids = list("abcdefghij")
        for one in "aej":
            self.assertEqual(order.halve(ids, lambda c: one in c), [one])
        self.assertEqual(order.halve(ids, lambda c: {"b", "i"} <= set(c)), ["b", "i"])
        many, runs = list(range(1900)), []
        self.assertEqual(order.halve(many, lambda c: runs.append(1) or {3, 900, 1800} <= set(c)), [3, 900, 1800])
        self.assertLess(len(runs), 40)
        self.assertEqual(order.halve(many, lambda c: {3, 900, 1800} <= set(c), 5), many)        # out of tries: all of them, not nothing
        self.assertEqual(order.halve(ids, lambda c: "c" in c and ("h" not in c or "j" in c)), ["c"])   # h takes it back, j undoes that
        self.assertIsNone(order.halve(ids, lambda c: False))
        self.assertIsNone(order.halve([], lambda c: False))


@unittest.skipUnless(importlib.util.find_spec("pytest"), "needs pytest")
class Order(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="tw-o-"))
        self.addCleanup(shutil.rmtree, self.dir, True)

    def ask(self, files, *args, cmd=CMD, as_json=True):
        for name, text in files.items():
            (self.dir / name).parent.mkdir(parents=True, exist_ok=True)
            (self.dir / name).write_text(text, encoding="utf-8")
        before = order.files_in(self.dir)
        out, self.err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(self.err):
            code = tw.main(["order", "--cmd", cmd, "--dir", str(self.dir), "--seeds", "0", *(["--json"] if as_json else []), *args])
        self.assertEqual(order.files_in(self.dir), before)       # never the user's own folder
        return code, json.loads(out.getvalue()) if as_json and out.getvalue().startswith("{") else out.getvalue()

    def one(self, files, *args):
        code, res = self.ask(files, *args)
        self.assertEqual((code, len(res["findings"])), (1, 1), res)
        return res["findings"][0], res

    def test_a_clean_suite(self):
        code, res = self.ask({"test_a.py": "def test_x(): pass\ndef test_y(): assert 0\n", "test_b.py": "def test_z(): pass\n"}, "--seeds", "1")
        self.assertEqual((code, res["tests"], res["fail"], res["findings"], res["broke_off"]), (0, 3, 1, [], []))

    def test_broken_by_an_earlier_one(self):
        row, _ = self.one({"test_a.py": "S = []\ndef test_v(): assert not S\ndef test_m(): pass\ndef test_p(): S.append(1)\ndef test_n(): pass\n"})
        self.assertEqual((row["test"], row["why"], row["tests"], row["changes"]), ("test_a.py::test_v", "broken by", ["test_a.py::test_p"], [BACK]))
        self.assertIn("assert not [1]", row["says"])

    def test_an_install_that_points_at_the_folder(self):
        lib = {"lib/pk.py": "import os\nF = os.path.join(os.path.dirname(__file__), 'left.txt')\n",
               "test_a.py": "import os, pk\ndef test_v():\n    assert not os.path.exists(pk.F)\n    open(pk.F, 'w').close()\n"}
        with mock.patch.dict(os.environ, PYTHONPATH=str(self.dir / "lib")):      # as a .pth file of `pip install -e` does
            row, res = self.one(lib)                                             # ask() checks that the real folder stays as it was
        self.assertEqual((row["changes"], res["left_behind"]), ([AGAIN], ["lib/left.txt"]))

    def test_refuses_to_test_the_real_files(self):
        code, _ = self.ask({"lib/pk.py": "", "test_a.py": "import pk\ndef test_v(): pass\n",
                            "conftest.py": f"import sys\nsys.path.insert(0, {str(self.dir / 'lib')!r})\n"})
        self.assertEqual(code, 2)
        self.assertIn("import pk from your own folder", self.err.getvalue())

    def test_a_shuffling_option_in_the_command(self):
        code, _ = self.ask({"test_a.py": "def test_v(): pass\n"}, cmd=CMD + " --random-order")
        self.assertEqual(code, 2)
        self.assertIn("take the option out", self.err.getvalue())

    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_a_version_file_that_git_ignores(self):
        files = {".gitignore": "_version.py\n", "pk/__init__.py": "from ._version import V\n", "pk/_version.py": "V = 1\n", "junk/_version.py": "",
                 "test_a.py": "import os, pk\ndef test_v(): assert pk.V and not os.path.exists('junk')\n"}
        subprocess.run(["git", "init", "-q", str(self.dir)], check=True)
        code, res = self.ask(files)
        self.assertEqual((code, res["tests"], res["fail"]), (0, 1, 0))

    def test_needs_an_earlier_one(self):
        row, _ = self.one({"test_a.py": "S = []\ndef test_h(): S.append(1)\ndef test_m(): pass\ndef test_v(): assert S\n"})
        self.assertEqual((row["test"], row["why"], row["tests"]), ("test_a.py::test_v", "needs", ["test_a.py::test_h"]))

    def test_fails_as_it_is_and_passes_backwards(self):
        row, res = self.one({"test_a.py": "S = []\ndef test_p(): S.append(1)\ndef test_m(): pass\ndef test_v(): assert not S\n"})
        self.assertEqual((row["as it is"], row["why"], row["tests"], res["fail"]), ("fails", "broken by", ["test_a.py::test_p"], 1))

    def test_leaves_something_behind(self):
        row, res = self.one({"test_a.py": "from pathlib import Path\ndef test_v():\n    assert not Path('o.txt').exists()\n    Path('o.txt').write_text('x')\n"})
        self.assertEqual((row["changes"], res["left_behind"]), ([AGAIN], ["o.txt"]))

    def test_broken_by_what_another_leaves_in_the_folder(self):
        row, _ = self.one({"test_a.py": "from pathlib import Path\ndef test_v(): assert not Path('o.txt').exists()\ndef test_m(): pass\ndef test_p(): Path('o.txt').write_text('x')\n"})
        self.assertEqual((row["changes"], row["why"], row["tests"]), (["a second time in the same folder", BACK], "broken by", ["test_a.py::test_p"]))

    def test_needs_another_file_to_be_imported(self):
        row, _ = self.one({"test_a.py": "import sys\ndef test_v(): assert 'made_up' in sys.modules\n", "test_b.py": "def test_x(): pass\n",
                           "test_c.py": "import sys\nsys.modules['made_up'] = 1\ndef test_y(): pass\n"})
        self.assertEqual((row["changes"], row["why"], row["tests"]), ([ALONE], "needs", ["test_c.py::test_y"]))
        code, res = self.ask({}, "--no-alone")
        self.assertEqual((code, res["findings"]), (0, []))

    def test_one_that_comes_and_goes_is_not_blamed_on_the_order(self):
        count = self.dir.parent / (self.dir.name + ".n")
        self.addCleanup(lambda: count.unlink(missing_ok=True) if sys.version_info >= (3, 8) else None)
        code, res = self.ask({"test_a.py": f"from pathlib import Path\nF = Path({str(count)!r})\ndef test_v():\n    n = int(F.read_text()) if F.exists() else 0\n"
                                           "    F.write_text(str(n + 1))\n    assert n % 2 == 0\ndef test_x(): pass\n"})
        self.assertEqual((res["findings"], res["comes_and_goes"]), ([], ["test_a.py::test_v"]))
        self.assertEqual(code, 0)

    def test_one_bad_day_is_not_blamed_on_the_order(self):
        count = self.dir.parent / (self.dir.name + ".n")
        self.addCleanup(lambda: count.unlink() if count.exists() else None)
        code, res = self.ask({"test_a.py": f"from pathlib import Path\nF = Path({str(count)!r})\ndef test_v():\n    n = int(F.read_text()) if F.exists() else 0\n"
                                           "    F.write_text(str(n + 1))\n    assert n != 2\ndef test_x(): pass\n"})
        self.assertEqual((code, res["findings"], res["comes_and_goes"]), (0, [], ["test_a.py::test_v"]))

    def test_a_run_that_breaks_off_is_named(self):
        code, res = self.ask({"test_a.py": "import os\nS = []\ndef test_v():\n    if S: os._exit(7)\ndef test_p(): S.append(1)\n"})
        self.assertEqual(code, 1)
        self.assertEqual([(n, "exit 7" in w, w.endswith("test_a.py::test_v, and again")) for n, w in res["broke_off"]], [(BACK, True, True)])

    def test_the_same_with_a_settings_file_that_stops_early(self):
        row, _ = self.one({"pytest.ini": "[pytest]\naddopts = -x\n", "tests/test_a.py": "S = []\ndef test_v(): assert not S\ndef test_p(): S.append(1)\ndef test_bad(): assert 0\n"})
        self.assertEqual(row["test"], "tests/test_a.py::test_v")

    def test_two_that_only_act_together_show_in_a_shuffle(self):
        row, _ = self.one({"test_a.py": "S = set()\ndef test_p(): S.add(1)\ndef test_v(): assert len(S) < 2\ndef test_q(): S.add(2)\n"}, "--seeds", "6")
        self.assertEqual((row["test"], row["why"], sorted(row["tests"])), ("test_a.py::test_v", "broken by", ["test_a.py::test_p", "test_a.py::test_q"]))
        self.assertNotIn(BACK, row["changes"])

    def test_two_files_that_only_act_together_show_in_a_shuffle(self):
        row, _ = self.one({"shared.py": "S = set()\n", "test_a.py": "from shared import S\ndef test_p(): S.add(1)\n", "test_b.py": "from shared import S\ndef test_v(): assert len(S) < 2\n",
                           "test_c.py": "from shared import S\ndef test_q(): S.add(2)\n"}, "--seeds", "7")
        self.assertEqual(row["test"], "test_b.py::test_v")

    def test_a_first_run_that_was_luck(self):
        seen = self.dir.parent / (self.dir.name + ".s")
        self.addCleanup(lambda: seen.exists() and seen.unlink())
        code, res = self.ask({"test_a.py": f"from pathlib import Path\nF = Path({str(seen)!r})\ndef test_v():\n    had = F.exists()\n    F.write_text('x')\n    assert had\n"})
        self.assertEqual((code, res["findings"], res["comes_and_goes"]), (0, [], ["test_a.py::test_v"]))

    def test_top_limits_the_search_not_the_list(self):
        text = "S = []\n" + "".join(f"def test_v{i}(): assert not S\n" for i in range(3)) + "def test_p(): S.append(1)\n"
        code, res = self.ask({"test_a.py": text}, "--top", "1")
        self.assertEqual((code, [bool(r.get("tests")) for r in res["findings"]]), (1, [True, False, False]))
        few = res["runs"]
        code, res = self.ask({})
        self.assertEqual([r["tests"] for r in res["findings"]], [["test_a.py::test_p"]] * 3)
        self.assertEqual(res["runs"], few + 4)          # two for each more: alone, and with the one that is known

    def test_what_the_copy_holds(self):
        subprocess.run(["git", "-C", str(self.dir), "init", "-q"], check=True)
        code, res = self.ask({".gitignore": "secret.txt\n", "secret.txt": "x", "src/pk/__init__.py": "X = 1\n", "tests/test_a.py":
                              "import subprocess\nfrom pathlib import Path\nfrom pk import X\ndef test_v():\n    assert not Path('secret.txt').exists()\n"
                              "    assert b'test_a.py' in subprocess.run(['git', 'ls-files'], capture_output=True).stdout\n"})
        self.assertEqual((code, res["tests"], res["fail"]), (0, 1, 0))

    def test_text(self):
        _, out = self.ask({"test_a.py": "S = []\ndef test_v(): assert not S\ndef test_p(): S.append(1)\n"}, as_json=False)
        self.assertIn("ORDER test_a.py::test_v", out)
        self.assertIn("broken by test_a.py::test_p", out)
        self.assertIn("2 tests, 0 fail as it is, 1 lean on", out)
        _, out = self.ask({"test_a.py": "S = []\ndef test_v(): assert not S\ndef test_w(): assert not S\ndef test_p(): S.append(1)\n"}, as_json=False)
        self.assertEqual(out.count("ORDER "), 1)
        self.assertIn("and 1 more like it: test_", out)

    def test_a_python_that_lives_in_the_folder(self):
        import venv
        venv.create(self.dir / ".venv", system_site_packages=True, with_pip=False)
        name = ".venv/" + ("Scripts/python" if os.name == "nt" else "bin/python")
        if subprocess.run([str(self.dir / name), "-c", "import pytest"], capture_output=True).returncode:
            self.skipTest("pytest stands in an environment of its own")
        files = {"test_a.py": "import sys\nS = []\ndef test_v(): assert '.venv' in sys.prefix and not S\ndef test_p(): S.append(1)\n"}
        for cmd in (name, f'"{self.dir / name}"'):
            code, res = self.ask(files, cmd=cmd + " -m pytest -q")
            self.assertEqual((code, res["fail"], [r["test"] for r in res["findings"]]), (1, 0, ["test_a.py::test_v"]))

    def test_no_answer(self):
        self.assertEqual(self.ask({"a.txt": "x"})[0], 2)
        self.assertIn("no test ran", self.err.getvalue())
        self.assertEqual(self.ask({"test_a.py": "def test_x(): pass\n"}, cmd=f'"{sys.executable}" -c "print(1)"')[0], 2)
        self.assertEqual(self.ask({}, cmd=f'"{sys.executable}" -m pytest "{self.dir}"')[0], 2)
        self.assertIn("names your folder", self.err.getvalue())
        self.assertEqual(self.ask({}, "--setup", "exit 3")[0], 2)
        self.assertEqual(self.ask({}, "--seeds", "-1")[0], 2)

    def test_never_ended(self):
        code, _ = self.ask({"test_a.py": "import time\ndef test_x(): time.sleep(60)\n"}, "--timeout", "4")
        self.assertEqual(code, 3)
        code, res = self.ask({"test_a.py": "import time\nS = []\ndef test_v():\n    if S: time.sleep(60)\ndef test_p(): S.append(1)\n"}, "--timeout", "6")
        self.assertEqual((code, "did not end" in res["broke_off"][0][1]), (1, True))


if __name__ == "__main__":
    unittest.main()
