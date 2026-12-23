"""Waits that a busy runner breaks (part of `tw.py lint`)."""
# harvestwright: anomalyco-opencode https://github.com/anomalyco/opencode tier A 2026-12-23
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import waits  # noqa: E402


class Waits(unittest.TestCase):
    def check(self, suffix, wanted, *texts):
        for text in texts:  # wanted: the findings of each text as [(line, words of the finding)]
            found = waits.find(text, suffix)
            self.assertEqual([line for line, _ in found], [line for line, _ in wanted], (text, found))
            for (_, why), (_, words) in zip(found, wanted):
                self.assertIn(words, why, text)

    def test_python_waits_that_are_left_alone(self):
        for loop in ("end = time.monotonic() + 9\nwhile time.monotonic() < end:", "while not ready():", "\ufeffwhile not ready():",
                     "while True:\n    if clock.monotonic() > end: raise TimeoutError", "while not deadline.passed():",
                     "for i in range(9):\n    left = end - time.time()\n    if left < 0: raise TimeoutError",
                     "for i in range(1000):\n    if ready(): break", "for i in range(most):\n    if ready(): break",
                     "left = 30\nwhile not ready() and left > 0:\n    left -= .05",
                     "n = 0\nwhile True:\n    if poll(): n += 1\n    if n > 4: break"):
            self.check(".py", [], loop + "\n    time.sleep(.05)\n")
        self.check(".py", [], "async def f():\n    await asyncio.sleep(1)\n    x = 'time.sleep(1)'\n", "time.sleep(0)")

    def test_other_waits_that_are_left_alone(self):
        self.check(".ts", [], "while (Date.now() < end) { await Bun.sleep(10) }", "while (!done) await Bun.sleep(5)",
                   "for (;;) { if (ok()) break; if (performance.now() > end) throw e; await Bun.sleep(5) }", "await Bun.sleep(0)",
                   "for (let i = 0; i < 9; i++) { const left = end - Date.now(); if (!left) throw e; await Bun.sleep(5) }",
                   "for (let i = 0; i < most; i++) { if (ok()) return; await Bun.sleep(5) }", "await new Promise((r) => setTimeout(r))",
                   "let n = 0; while (true) { if (await poll()) { n++ } if (n > 4) break; await Bun.sleep(5) }",
                   "await Promise.race([job, Bun.sleep(2_000).then(() => { throw new Error('late') })])",
                   "await Promise.race([job(1), new Promise((resolve) => setTimeout(resolve, 1000))])",
                   "const late = new Promise((_, reject) => setTimeout(() => reject(new Error('late')), 1000))",
                   "queue.add(new Promise((resolve) => setTimeout(() => resolve(42), 100)))", "const s = `await ${'x'} Bun.sleep(5)`",
                   "queue.add(new Promise<string>((resolve) => setTimeout(resolve, 100, 'slow')))",
                   "// for the user await Task.Delay(5) is a wait", "/* Bun.sleep(5) */ x = y.replace(/'/g, '')",
                   "do { Thread.Sleep(5); } while (watch.ElapsedMilliseconds < 100);", "run('await Bun.sleep(5)') // Bun.sleep(5)",
                   "for (int i = 0; i < 9; i++) { if (Ok()) break; await Task.Delay(TimeSpan.FromSeconds(1)); }")

    def test_a_counted_wait_says_how_long_it_really_waits(self):
        for loop, words in (("for _ in range(100):\n  if ready():\n    break", "100 tries x 10 ms = 1 s"),
                            ("n = 0\nwhile not ready() and n < 9:\n  n += 1", " 9 tries x 10 ms = 90 ms"),
                            ("n = 0\nwhile True:\n  if ready(): break\n  n += 1\n  if n > 9: raise E", " 9 tries"),
                            ("n = 9\nwhile n:\n  if ready(): break\n  n -= 1", " 9 tries"),
                            ("s = 0\nwhile not ready():\n  if s >= .2: pytest.fail('late')\n  s += .01", " 20 tries x 10 ms")):
            self.check(".py", [(loop.count("\n") + 2, words)], loop + "\n  time.sleep(.01)\n", loop + "\n  await asyncio.sleep(.01)")
        self.check(".py", [(3, " 4 tries x 250 ms = 1 s")], "for i in range(1, 5):\n  if ready(): break\n  time.sleep(0.1 * i)")
        self.check(".ts", [(1, "100 tries x 10 ms = 1 s")], "for (let i = 0; i < 1_00 && !ok(); i++) await Bun.sleep(10)",
                   "for (let i = 0; i < 100; i++) { if (ok()) return; await delay(10) }",
                   "int n = 100; while (n-- > 0 && !Ok()) { Thread.Sleep(10); }",
                   "let n = 0; while (true) { if (ok()) break; if (++n > 100) { throw e } await Bun.sleep(10) }",
                   "let n = 0; do { if (ok()) break; await Bun.sleep(10) } while (++n < 100)",
                   "for (int i = 0; i < 100; i++) { if (Ok()) break; await Task.Delay(10, CancellationToken.None); }")

    def test_sleeps_of_a_fixed_length(self):
        self.check(".py", [(2, "fixed")], "from time import sleep\nsleep(1)\n", "for x in y:\n    time.sleep(2)\n",
                   "for i in range(3):\n    stamps.append(time.time()); time.sleep(1)\n",
                   "for i in range(60):\n    send(i); time.sleep(1)\n    if i == 59: break\n",
                   "print 'x'\ntime.sleep(1)\nrun('time.sleep(1)')\n")  # Python 2 is read line by line
        self.check(".py", [(3, "fixed"), (4, "fixed")], "for i in range(3):\n  def f():\n    time.sleep(1)\n  time.sleep(1)\n")
        self.check(".ts", [(1, "fixed")], "await Bun.sleep(5)", "await new Promise<void>((r) => setTimeout(r, 5))",
                   "await new Promise(r => { setTimeout(() => r(), 5) })", "await page.waitForTimeout(5)",
                   "for (const x of xs) { await Bun.sleep(5) }", "for (let i = 0; i < 3; i++) { await Bun.sleep(5) }",
                   "for (let i = 0; i < 3; i++) { it('a', async () => { await Bun.sleep(5) }); if (x) break }",
                   "for (let i = 0; i < 9; i++) { await all(xs.map(x => { return f(x) })); await Bun.sleep(1000) }",
                   "for (let i = 0; i < 3; i++) { stamps.push(Date.now()); await Bun.sleep(5) }",
                   "while (DateTime.UtcNow < end) { async Task Slow() { await Task.Delay(100); } await Slow(); }",
                   "const s = `${await Bun.sleep(5)}`", "const s = 'it' + a / b; await Bun.sleep(5) / 1",
                   "const f = (x) => /[`]/.test(x); await Bun.sleep(5)", "const f = () => { /`/.test(x) }; await Bun.sleep(5)",
                   "render(<p>Press ` to open</p>); await Bun.sleep(5)", 'var p = @"C:\\"; Thread.Sleep(5);')

    def test_long_and_broken_files_end_soon(self):
        for part in ("Bun.sleep(1);", "for(;;){Bun.sleep(1);", "while(a<1){Bun.sleep(1);a++;", "`${", "\\'", "/*", "=/[a", '@"', "a=", "\n",
                     " ", "new Promise( ", "time.sleep(1)\n", "((", "a.", "new Promise(" + " " * 30000, "function " + " " * 60000):
            text = "await Bun.sleep(1); time.sleep(1)\n" + part * (65000 // len(part))
            for suffix in (".ts", ".py"):
                start = time.process_time()  # processor time: what other programs do does not count
                waits.find(text, suffix)
                self.assertLess(time.process_time() - start, 6, (part[:30], suffix))

    def test_odd_numbers(self):
        for text in ("time.sleep(1e999)", "time.sleep(%s)" % ("9" * 5000), "time.sleep()", "time.sleep(*a)", "\0", "",
                     "for i in range(%s):\n  time.sleep(1)\n  break" % ("9" * 400), "Bun.sleep(9.9.9)", "Bun.sleep(1 *)"):
            for suffix in (".py", ".ts", ".cs", ""):
                self.assertIsInstance(waits.find(text, suffix), list)


if __name__ == "__main__":
    unittest.main()
