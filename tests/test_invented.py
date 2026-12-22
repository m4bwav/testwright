# harvestwright: ishandutta2007-claude-agent-orchestration https://github.com/ishandutta2007/claude-agent-orchestration tier - 2026-12-22
import io
import json
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import invented  # noqa: E402
import tw  # noqa: E402


def names(text, kind="invented"):
    return [name for _, name, k in invented.scan_text(text) if k == kind]


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = tw.main(["invented", *argv])
    return code, out.getvalue(), err.getvalue()


class Scan(unittest.TestCase):
    def test_measurement_names(self):
        self.assertEqual(names("const s = {\n  cpuUsage: Math.random() * 30 + 5,\n  p95: 50 + Math.random() * 30,\n};\n"),
                         ["cpuUsage", "p95"])
        self.assertEqual(names("accuracy = 0.85 + random.random() * 0.1\nmodel.loss = np.random.uniform(0.2, 1.0)\n"),
                         ["accuracy", "model.loss"])
        self.assertEqual(names("  coverage: `${Math.floor(Math.random() * 30) + 70}%`,\n"), ["coverage"])

    def test_name_from_the_object_around_it(self):
        self.assertEqual(names("traffic: {\n  weekly: Math.floor(Math.random() * 50),\n}\n"), ["weekly"])

    def test_value_on_the_next_line(self):
        self.assertEqual(names("score = round(\n    random.uniform(0.5, 1), 2)\n"), ["score"])
        self.assertEqual(names("score = round(\n    random.uniform(0.5, 1), ndigits=2)\n"), ["score"])

    def test_a_neighbour_in_the_same_object_counts_but_not_in_another(self):
        text = "a = {\n  latency: Math.random(),\n  pool: Math.random(),\n}\nb = {\n  pool: Math.random(),\n}\n"
        self.assertEqual([n for n, _, _ in invented.scan_text(text)], [2, 3])

    def test_outcomes(self):
        self.assertEqual(names("const success = Math.random() > 0.1;\n"), ["success"])
        self.assertEqual(names("function isHealthy() {\n  return Math.random() > 0.1;\n}\n"), ["isHealthy"])

    def test_honest_uses_stay_quiet(self):
        for line in ("const id = Math.random().toString(36);", "delay = base + random.uniform(0, 1)",
                     "if (Math.random() < this.config.samplingRate) return;", "weights[i] = Math.random() - 0.5;",
                     "x: Math.random() * width,", "const pick = items[Math.floor(Math.random() * items.length)];",
                     "time.sleep(random.uniform(1, 2))", "retryDelay = Math.random() * 100;", "seed = random.randint(0, 9)",
                     "# accuracy = random.random()", "// latency: Math.random(),", "error_rate = errors / total"):
            self.assertEqual(invented.scan_text(line + "\n"), [], line)

    def test_a_real_value_with_noise_is_mixed(self):
        self.assertEqual(names("rate = measured.rate + random.uniform(-0.1, 0.1)\n", "mixed"), ["rate"])
        self.assertEqual(names("cpu = n > 0 ? 35 + Math.random() * 30 : 0;\n"), ["cpu"])

    def test_the_function_is_named_past_async_and_control_blocks(self):
        for text, line in (("async function measureLatency() {\n  return 20 + Math.random() * 80;\n}\n", 2),
                           ("async def latency():\n    return random.random()\n", 2),
                           ("  async getLatency(): Promise<number> {\n    return Math.random() * 80;\n  }\n", 2),
                           ("function latency(a) {\n  if (a) {\n    return Math.random();\n  }\n}\n", 3)):
            self.assertEqual([(n, k) for n, _, k in invented.scan_text(text)], [(line, "invented")], text)

    def test_an_animation_duration_is_not_a_measurement(self):
        for text in ("p = {\n  left: Math.random() * 100,\n  duration: 2 + Math.random(),\n}\n",
                     "p = { opacity: 1, duration: 2 + Math.random() };\n",
                     "a.style = { animationDuration: Math.random() };\n"):
            self.assertEqual(invented.scan_text(text), [], text)
        self.assertEqual(names("r = {\n  ok: true,\n  duration: Math.random(),\n}\n"), ["duration"])
        self.assertEqual(names("r = {\n  width: 5,\n  latency: Math.random(),\n}\n"), ["latency"])

    def test_names_imported_from_random(self):
        self.assertEqual(names("from random import randint\nerrors = randint(0, 9)\n"), ["errors"])
        self.assertEqual(names("from random import (\n    choice,\n    uniform as u,  # x\n)\nlatency = u(0, 9)\n"), ["latency"])
        self.assertEqual(invented.scan_text("errors = randint(0, 9)\nfrom random import choice\n"), [])

    def test_line_numbers_match_an_editor(self):
        self.assertEqual(invented.scan_text("a\f\u2028b\r\n\r\nlatency = random.random()\r\n"), [(3, "latency", "invented")])

    def test_slow_inputs_stay_quick(self):
        call = "Math.random()"
        inputs = {"spaces": ("a:" + " " * 900 + call + "\n") * 20,
                  "calls": ("  " + ",".join([call] * 68) + "\n") * 2000,
                  "calls in one value": ("  a: [" + ",".join([call] * 68) + "],\n") * 2000,
                  "letters": "".join(" " * (80 - n) + "a" * 910 + "\n" for n in range(80))
                             + (" " * 90 + "latency: " + call + ",\n") * 200,
                  "brackets": ("f()" * 320 + "{\n") * 500 + ("a=(" * 300 + "\n") * 500}
        for name, text in inputs.items():
            start = time.perf_counter()
            invented.scan_text(text)
            self.assertLess(time.perf_counter() - start, 5, name)  # each took far longer, or grew faster than its size

    def test_a_minified_line_is_passed_over(self):
        self.assertEqual(invented.scan_text("a={b:function(c){return c}};" * 2000 + "x={latency:Math.random()}"), [])


class Command(unittest.TestCase):
    def test_folder_skips_tests_and_mocks_but_a_named_file_is_read(self):
        with tempfile.TemporaryDirectory() as d:
            for rel in ("src/a.py", "tests/test_a.py", "src/mocks/b.py", "bench/c.py", "node_modules/d.js"):
                p = Path(d, rel)
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("latency = random.random()\n" if p.suffix == ".py" else "latency = Math.random()\n", "utf-8")
            code, out, _ = run(d, "--json")
            rep = json.loads(out)
            self.assertEqual((code, rep["files"], rep["invented"]), (1, 1, 1))
            self.assertEqual(json.loads(run(d, "--all", "--json")[1])["files"], 4)
            self.assertEqual(run(str(Path(d, "tests/test_a.py")))[0], 1)

    def test_exit_codes(self):
        with tempfile.TemporaryDirectory() as d:
            code, _, err = run(d)
            self.assertEqual((code, "no JavaScript" in err), (0, True))
            Path(d, "a.py").write_text("rate = measured + random.random()\n", "utf-8")
            code, out, _ = run(d, "--mixed")
            self.assertEqual((code, "mixed rate" in out), (0, True))
            self.assertEqual(run(str(Path(d, "nope")))[0], 2)


if __name__ == "__main__":
    unittest.main()
