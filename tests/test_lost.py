import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import lost  # noqa: E402
import tw  # noqa: E402

T = "def test_a():\n    assert 1\n"
CASE = "import unittest\n\n\nclass Shop(unittest.TestCase):\n    def test_a(self):\n        pass\n"


def flow(*runs):
    return "jobs:\n  t:\n    steps:\n      - uses: actions/checkout@v5\n" + "".join("      - run: %s\n" % r if isinstance(r, str) else "      - working-directory: %s\n        run: %s\n" % r for r in runs)


class Lost(unittest.TestCase):
    def look(self, files, *cmd):
        with tempfile.TemporaryDirectory() as d:
            for name, text in files.items():
                p = Path(d, name)
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(text, encoding="utf-8", newline="\n")
            return lost.look(d, cmd)

    def missing(self, run, files, more=()):
        files = dict(files, **dict(more))
        files[".github/workflows/ci.yml"] = flow(run)
        return [r["file"] for r in self.look(files)["not_run"]]

    def test_a_list_kept_by_hand(self):
        two = {"tests/test_a.py": CASE, "tests/test_b.py": CASE}
        self.assertEqual(self.missing("python tests/test_a.py", two), ["tests/test_b.py"])
        self.assertEqual(self.missing("python tests/test_a.py && python tests/test_b.py", two), [])
        self.assertEqual(self.missing("python -m unittest tests.test_a", two), ["tests/test_b.py"])
        self.assertEqual(self.missing("python -m unittest tests.test_a tests.test_b", two), [])

    def test_a_test_file_that_is_run_brings_the_ones_it_names(self):
        files = {"tests/test_a.py": CASE + "\n\nfrom test_b import Shop as B  # noqa\n", "tests/test_b.py": CASE, "tests/test_c.py": CASE + "\n    def test_d(self):\n        pass\n", "tests/test_d.py": CASE}
        self.assertEqual(self.missing("python tests/test_a.py", files), ["tests/test_c.py", "tests/test_d.py"])
        self.assertEqual(self.missing("python tests/test_c.py", files), ["tests/test_a.py", "tests/test_b.py", "tests/test_d.py"])         # a method called test_d is not the file

    def test_a_package_or_folder_that_a_run_file_names(self):
        files = {"tests/test_a.py": CASE + "\n\nfrom pack import Shop as B  # noqa\nSEEN = 'tests/typed'\n", "tests/pack/__init__.py": CASE, "tests/typed/test_t.py": T, "tests/other/__init__.py": "import pytest\n" + T, "tests/other/test_o.py": T}
        self.assertEqual(self.missing("python tests/test_a.py", files), ["tests/other/__init__.py", "tests/other/test_o.py"])

    def test_what_pytest_comes_to(self):
        files = {"tests/test_a.py": T, "tests/deep/b_test.py": T, "extra/test_c.py": T, "tests/checks.py": "import pytest\n" + T}
        odd = ["tests/checks.py"]
        for run, want in (("pytest", odd), ("pytest tests", ["extra/test_c.py"] + odd), ("pytest --cov pkg tests -k 'not slow'", ["extra/test_c.py"] + odd), ("pytest --cov --ignore=extra", ["extra/test_c.py"] + odd),
                          ("pytest tests/deep", ["extra/test_c.py", "tests/checks.py", "tests/test_a.py"]), ("pytest --ignore=extra", ["extra/test_c.py"] + odd),
                          ("pytest --ignore extra --ignore tests/deep", ["extra/test_c.py"] + odd),   # a folder that is named was not forgotten
                          ("pytest tests/${{ matrix.part }}", ["extra/test_c.py"] + odd),
                          ("pytest tests/test_a.py::test_a", ["extra/test_c.py", "tests/checks.py", "tests/deep/b_test.py"]), ("cd tests && pytest", ["extra/test_c.py"] + odd),
                          (("tests/deep", "python -m pytest"), ["extra/test_c.py", "tests/checks.py", "tests/test_a.py"])):
            with self.subTest(run):
                self.assertEqual(self.missing(run, files), want)

    def test_the_folder_stays_for_the_next_line_of_a_step(self):
        files = {"tests/test_a.py": CASE, "tests/test_b.py": CASE, "extra/test_c.py": CASE}
        block = "|\n          %s"
        for lines, want in ((("cd tests", "python test_a.py"), ["extra/test_c.py", "tests/test_b.py"]), (("cd tests", "pytest"), ["extra/test_c.py"]),
                            (("cd tests", "cd -", "pytest"), []), (("cd tests", "cd ..", "cd -", "pytest"), ["extra/test_c.py"]), (("cd tests", "cd $GITHUB_WORKSPACE", "pytest"), []), (("pushd tests", "popd", "pytest"), []),
                            (("(cd tests && ls)", "pytest"), []), (("cd nowhere", "pytest"), []), (("cd tests", "pytest", "cd ..", "pytest extra"), [])):
            with self.subTest(lines):
                self.assertEqual(self.missing(block % "\n          ".join(lines), files), want)
        self.assertEqual(self.missing("bash go.sh", dict(files, **{"go.sh": "cd tests\npytest\n"})), ["extra/test_c.py"])
        self.assertEqual(self.missing("make", dict(files, Makefile="test:\n\tcd tests && ls\n\tpytest\n")), [])      # there each line starts anew

    def test_a_file_that_the_command_names(self):
        plain, odd = CASE + "\n\ndef test_b():\n    pass\n", "class ShopTest:\n    def test_a(self):\n        pass\n"
        for run, text in (("python -m unittest tests.test_a", plain), ("python -m unittest tests/test_a.py", plain), ("pytest tests/test_a.py", odd)):
            with self.subTest(run):
                out = self.look({"tests/test_a.py": text, ".github/workflows/ci.yml": flow(run)})
                self.assertEqual(([r["file"] for r in out["not_seen"]], len(out["commands"])), (["tests/test_a.py"], 1))
        out = self.look({"tests/test_a.py": plain, "tests/all.py": "import test_a\ntest_a.test_b()\n", ".github/workflows/ci.yml": flow("python -m unittest tests/test_a.py", "python tests/all.py")})
        self.assertEqual(out["not_seen"], [])                                          # another file names it, and may call the function

    def test_a_word_alone_in_tox(self):
        files = {"tests/test_a.py": CASE}
        for ini, want in (("[testenv]\ndeps =\n  pytest\n  tox\ncommands =\n  pytest\n", ["pytest"]), ("[testenv]\ncommands =\n  ls\ndeps =\n  pytest\n", []), ("[testenv]\ncommands_pre =\n  pytest\n", ["pytest"])):
            with self.subTest(ini):
                self.assertEqual(self.look(dict(files, **{"tox.ini": ini, ".github/workflows/ci.yml": flow("tox")}))["commands"], want)

    def test_a_tool_behind_options(self):
        files = {"tests/test_a.py": CASE, "tests/test_b.py": CASE, "tox.ini": "[testenv]\ncommands = pytest tests/test_a.py\n", "pixi.toml": "[tasks]\ntests = 'pytest tests/test_a.py'\n"}
        for run in ("tox -e py", "uvx tox", "uvx --with tox-uv tox -e py", "uv run --group=dev tox", "uv tool run --with tox-uv --python 3.12 tox", "python -m tox", "uvx --quiet tox", "pixi run -e dev tests"):
            with self.subTest(run):
                self.assertEqual(self.missing(run, files), ["tests/test_b.py"])
        self.assertEqual(self.look(dict(files, **{".github/workflows/ci.yml": flow("uvx --with tox ruff check")}))["commands"], [])

    def test_a_variable_with_options_is_no_place(self):
        files = {"tests/test_a.py": T, "extra/test_c.py": T}
        for word in ("$(ARGS)", "$PYTEST_ARGS", "${EXTRA_FLAGS}", "$@", "${{ inputs.pytest-args }}", "${{ matrix.args }}"):
            with self.subTest(word):
                self.assertEqual(self.missing("pytest tests %s" % word, files), ["extra/test_c.py"])
        self.assertEqual(self.missing("pytest tests $FOLDER", files), [])              # that one may be a place

    def test_pytest_settings(self):
        files = {"tests/test_a.py": T, "tests/checks.py": "import pytest\n" + T, "extra/test_c.py": T, "tests/test_pack/__init__.py": T}
        self.assertEqual(self.missing("pytest", files, {"pytest.ini": "[pytest]\ntestpaths = tests\n"}.items()), ["extra/test_c.py", "tests/checks.py"])
        self.assertEqual(self.missing("pytest", files, {"pyproject.toml": "[tool.pytest.ini_options]\npython_files = [\n  'test_*.py',\n  'check*.py',\n]\n"}.items()), [])
        self.assertEqual(self.missing("pytest", files, {"setup.cfg": "[tool:pytest]\nnorecursedirs = extra\n"}.items()), ["extra/test_c.py", "tests/checks.py"])

    def test_unittest_options_without_a_space(self):
        self.assertEqual(self.missing("python -m unittest discover -stests -p*_a.py", {"tests/test_a.py": CASE, "tests/test_b.py": CASE}), ["tests/test_b.py"])

    def test_what_unittest_comes_to(self):
        files = {"tests/test_a.py": CASE, "tests/deep/test_b.py": CASE, "tests/pack/__init__.py": "", "tests/pack/test_c.py": CASE}
        for run, want in (("python -m unittest discover -s tests", ["tests/deep/test_b.py"]), ("python -m unittest discover tests", ["tests/deep/test_b.py"]),
                          ("python -m unittest discover -s tests -p 'test_a*.py'", ["tests/deep/test_b.py", "tests/pack/test_c.py"]), ("python -m unittest discover --start-directory=tests/deep", ["tests/pack/test_c.py", "tests/test_a.py"])):
            with self.subTest(run):
                self.assertEqual(self.missing(run, files), want)

    def test_the_way_through_make_tox_nox_and_scripts(self):
        files = {"tests/test_a.py": T, "extra/test_c.py": T}
        for run, name, text in (("make check", "Makefile", "check:\n\tpytest tests\n"), ("tox -e py312", "tox.ini", "[testenv]\ndeps = pytest\ncommands =\n    pytest {posargs:tests}\n"),
                                ("nox -s tests", "noxfile.py", "import nox\n\n\ndef tests(session):\n    session.install('pytest')\n    session.run('pytest', 'tests')\n"),
                                ("uv run tox", "pyproject.toml", "[tool.tox.env_run_base]\ncommands = [['pytest', 'tests']]\n"), ("scripts/test", "scripts/test", "#!/bin/sh\npytest tests \"$@\"\n"), ("./ci.sh", "ci.sh", "pytest \\\n  tests\n")):
            with self.subTest(run):
                self.assertEqual(self.missing(run, files, {name: text}.items()), ["extra/test_c.py"])

    def test_an_installation_is_no_run(self):
        for run in ("pip install pytest", "python -m pip install -r r.txt pytest-cov", "uv add pytest"):
            out = self.look({"tests/test_a.py": T, ".github/workflows/ci.yml": flow(run)})
            self.assertEqual((out["commands"], out["not_run"]), ([], []), run)
        self.assertEqual(self.missing("pip install pytest && pytest tests", {"tests/test_a.py": T, "extra/test_c.py": T}), ["extra/test_c.py"])

    def test_the_same_name_twice(self):
        text = T + "\n\n" + T + "\n\nclass TestShop:\n    def test_b(self):\n        pass\n\n    def test_b(self):\n        pass\n\n    def help(self):\n        pass\n\n    def help(self):\n        pass\n"
        self.assertEqual([(r["name"], r["line"], r["again"]) for r in self.look({"test_a.py": text})["twice"]], [("test_a", 1, 5), ("TestShop.test_b", 10, 13)])
        kept = "def test_a():\n    pass\n\n\nFIRST = test_a\n\n\ndef test_a():\n    pass\n\n\n@register\ndef test_b():\n    pass\n\n\n@register\ndef test_b():\n    pass\n"
        self.assertEqual(self.look({"test_a.py": kept})["twice"], [])
        self.assertEqual(len(self.look({"test_a.py": "import pytest\n\n\n@pytest.mark.parametrize('n', [1])\ndef test_a(n):\n    pass\n\n\n" + T})["twice"]), 1)

    def test_names_that_the_runner_passes_over(self):
        text = "class ShopTest:\n    def test_a(self):\n        pass\n\n\nclass TestMade:\n    def __init__(self):\n        pass\n\n    def test_b(self):\n        pass\n\n\nclass Shared:\n    def test_c(self):\n        pass\n\n\nclass TestUse(Shared):\n    pass\n\n\nclass Old(Base):\n    def test_d(self):\n        pass\n"
        self.assertEqual([(r["line"], r["tests"]) for r in self.look({"test_a.py": text})["not_seen"]], [(1, 1), (6, 1)])
        self.assertEqual([r["line"] for r in self.look({"test_a.py": text, "pytest.ini": "[pytest]\npython_classes = Test* *Test\n"})["not_seen"]], [6])
        plain = {"tests/test_a.py": CASE + "\n\n" + T}
        self.assertEqual([(r["line"], r["tests"]) for r in self.look(plain, "python -m unittest discover -s tests")["not_seen"]], [(9, 1)])
        self.assertEqual(self.look(plain, "python -m unittest discover -s tests", "pytest tests")["not_seen"], [])

    def test_a_script_that_calls_its_tests_by_name(self):
        text = "def test_a():\n    pass\n\n\ndef test_b():\n    pass\n\n\nif __name__ == '__main__':\n    test_a()\n"
        self.assertEqual([r["line"] for r in self.look({"tests/test_a.py": text}, "python tests/test_a.py")["not_seen"]], [5])
        self.assertEqual(self.look({"tests/test_a.py": text + "    for n in list(globals()):\n        print(n)\n"}, "python tests/test_a.py")["not_seen"], [])

    def test_sample_code_is_left_alone(self):
        files = {"tests/test_a.py": "import pathlib\nHERE = pathlib.Path('tests/functional')\n" + T, "tests/functional/sample.py": T + T, "tests/fixtures/test_x.py": T, "tests/test_broken.py": "def test_(:\n", "tests/odd.py": T}
        out = self.look(dict(files, **{".github/workflows/ci.yml": flow("pytest tests")}))
        self.assertEqual((out["not_run"], out["twice"], out["files"]), ([], [], 3))

    def cli(self, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            code = tw.main(["lost", *args])
        return code, out.getvalue()

    def test_exit_codes_and_output(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(self.cli(d)[0], 2)
            Path(d, "test_a.py").write_text(T, encoding="utf-8")
            code, text = self.cli(d)
            self.assertEqual(code, 0)
            self.assertIn("as if this ran", text)
            code, text = self.cli(d, "--cmd", "python other.py")
            self.assertEqual(code, 2)
            self.assertIn("none for Python tests", text)
            Path(d, "test_b.py").write_text(T, encoding="utf-8")
            code, text = self.cli(d, "--cmd", "pytest test_a.py", "--json")
            self.assertEqual((code, [r["file"] for r in json.loads(text)["not_run"]]), (1, ["test_b.py"]))
        self.assertEqual(subprocess.run([sys.executable, str(HERE.parent / "scripts" / "tw.py"), "lost", "no such folder"], capture_output=True, stdin=subprocess.DEVNULL).returncode, 2)


if __name__ == "__main__":
    unittest.main()
