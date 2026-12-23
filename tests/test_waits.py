"""Waits that a busy runner breaks (part of `tw.py lint`)."""
# harvestwright: anomalyco-opencode https://github.com/anomalyco/opencode tier A 2026-12-23
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import waits  # noqa: E402


def kinds(text, suffix):
    names = {"fixed": "fixed", "gives": "tries"}
    return [(line, names[why.split()[0]]) for line, why in waits.find(text, suffix)]


class Python(unittest.TestCase):
    def test_a_poll_with_a_deadline_is_left_alone(self):
        for loop in ("end = time.monotonic() + 9\nwhile time.monotonic() < end:",
                     "while not ready():", "while True:\n    if clock.monotonic() > end: raise TimeoutError",
                     "while not deadline.passed():"):
            self.assertEqual(kinds(loop + "\n    time.sleep(.05)\n", ".py"), [], loop)

    def test_a_counted_wait_says_how_long_it_really_waits(self):
        text = "def wait():\n    for _ in range(100):\n        if ready():\n            return\n        time.sleep(0.01)\n"
        (line, why), = waits.find(text, ".py")
        self.assertEqual(line, 5)
        self.assertIn("100 tries x 10 ms = 1 s", why)
        self.assertEqual(waits.find(text.replace("100", "1000"), ".py"), [])  # 10 s are enough
        self.assertEqual(kinds(text.replace("time.sleep(0.01)", "await asyncio.sleep(d)").replace("def", "async def"), ".py"),
                         [(5, "tries")])
        self.assertEqual(kinds("n = 0\nwhile not ready() and n < 9:\n    n += 1\n    time.sleep(.1)\n", ".py"), [(4, "tries")])

    def test_sleeps_of_a_fixed_length(self):
        self.assertEqual(kinds("time.sleep(1)\ntime.sleep(0)\nfor x in y:\n    time.sleep(2)\n", ".py"), [(1, "fixed"), (4, "fixed")])
        self.assertEqual(kinds("from time import sleep\nsleep(1)\n", ".py"), [(2, "fixed")])
        self.assertEqual(kinds("for i in range(3):\n    def f():\n        time.sleep(1)\n    time.sleep(1)\n", ".py"),
                         [(3, "fixed"), (4, "fixed")])
        self.assertEqual(kinds("async def f():\n    await asyncio.sleep(1)\n    x = 'time.sleep(1)'\n", ".py"), [])

    def test_python_that_does_not_parse_is_read_by_line(self):
        self.assertEqual(kinds("print 'x'\ntime.sleep(1)\nrun('time.sleep(1)')\n", ".py"), [(2, "fixed")])


class Braces(unittest.TestCase):
    def test_deadlines_conditions_yields_and_race_limits_are_left_alone(self):
        for text in ("while (Date.now() < end) { await Bun.sleep(10) }", "while (!done) await Bun.sleep(5)", "await Bun.sleep(0)",
                     "for (;;) { if (ok()) break; if (performance.now() > end) throw e; await Bun.sleep(5) }",
                     "await Promise.race([job, Bun.sleep(2_000).then(() => { throw new Error('late') })])",
                     "await Promise.race([job(1), new Promise((resolve) => setTimeout(resolve, 1000))])",
                     "const late = new Promise((_, reject) => setTimeout(() => reject(new Error('late')), 1000))",
                     "queue.add(new Promise((resolve) => setTimeout(() => resolve(42), 100)))",
                     "await new Promise((resolve) => setTimeout(resolve))", "// for the user await Task.Delay(5) is a wait",
                     "do { Thread.Sleep(5); } while (watch.ElapsedMilliseconds < 100);", "run('await Bun.sleep(5)') // Bun.sleep(5)",
                     "const s = `await ${'x'} Bun.sleep(5)`", "/* Bun.sleep(5) */ x = y.replace(/'/g, '')"):
            self.assertEqual(kinds(text, ".ts"), [], text)

    def test_counted_waits(self):
        (_, why), = waits.find("for (let i = 0; i < 1_00 && !ok(); i++) await Bun.sleep(10)", ".ts")
        self.assertIn("100 tries x 10 ms = 1 s", why)
        self.assertEqual(kinds("for (let i = 0; i < 50; i++) {\n  if (ok()) return\n  await delay(9)\n}", ".js"), [(3, "tries")])
        self.assertEqual(kinds("while (tries-- > 0 && !ok()) {\n  Thread.Sleep(10);\n}", ".cs"), [(2, "tries")])
        self.assertEqual(kinds("for (int i = 0; i < 9; i++) {\n  if (Ok()) break;\n  await Task.Delay(TimeSpan.FromSeconds(1));\n}", ".cs"), [])

    def test_sleeps_of_a_fixed_length(self):
        for text in ("await Bun.sleep(5)", "await new Promise<void>((r) => setTimeout(r, 5))",
                     "await new Promise(r => { setTimeout(() => r(), 5) })", "await page.waitForTimeout(5)",
                     "for (const x of xs) { await Bun.sleep(5) }", "for (let i = 0; i < 3; i++) { await Bun.sleep(5) }",
                     "for (let i = 0; i < 3; i++) { it('a', async () => { await Bun.sleep(5) }); if (x) break }",
                     "const s = `${await Bun.sleep(5)}`", "const s = 'it' + a / b; await Bun.sleep(5) / 1"):
            self.assertEqual(kinds(text, ".ts"), [(1, "fixed")], text)
        self.assertEqual(kinds('var p = @"C:\\"; Thread.Sleep(5);', ".cs"), [(1, "fixed")])


class Hostile(unittest.TestCase):
    def test_long_and_broken_files_end_soon(self):
        parts = ["Bun.sleep(1);", "for(;;){Bun.sleep(1);", "while(a<1){Bun.sleep(1);a++;", "`${", "\\'", "/*", "=/[a", '@"', "a=", "\n", " ",
                 "new Promise( ", "time.sleep(1)\n", "((", "a."]
        for part in parts:
            text = "await Bun.sleep(1); time.sleep(1)\n" + part * (65000 // len(part))
            for suffix in (".ts", ".py"):
                start = time.process_time()  # processor time: what other programs do does not count
                waits.find(text, suffix)
                self.assertLess(time.process_time() - start, 6, (part, suffix))

    def test_odd_numbers(self):
        for text in ("time.sleep(1e999)", "time.sleep(%s)" % ("9" * 5000), "time.sleep()", "time.sleep(*a)", "\0", "",
                     "for i in range(%s):\n  time.sleep(1)\n  break" % ("9" * 400), "Bun.sleep(9.9.9)", "Bun.sleep(1 *)"):
            for suffix in (".py", ".ts", ".cs", ""):
                self.assertIsInstance(waits.find(text, suffix), list)


if __name__ == "__main__":
    unittest.main()
