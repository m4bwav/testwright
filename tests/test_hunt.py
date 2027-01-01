import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import tw  # noqa: E402


def call(*args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = tw.main(list(args))
    return code, out.getvalue()


class HuntTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.led = os.path.join(self.d, "h", "hunt.json")

    def test_init_filters_by_kind(self):
        self.assertEqual(call("hunt", "init", "mygame", "--kind", "game", "--ledger", self.led)[0], 0)
        names = json.load(open(self.led, encoding="utf-8"))["strategies"]
        self.assertIn("game-bot-explore", names)
        self.assertNotIn("coverage-fuzz", names)
        self.assertEqual(call("hunt", "init", "mygame", "--kind", "game", "--ledger", self.led)[0], 2)

    def test_bad_kind_is_usage_error(self):
        self.assertEqual(call("hunt", "init", "x", "--kind", "toaster", "--ledger", self.led)[0], 2)

    def test_learning_shifts_picks(self):
        call("hunt", "init", "lib", "--kind", "framework", "--ledger", self.led)
        for _ in range(6):
            call("hunt", "record", "metamorphic", "--minutes", "10", "--bugs", "2", "--ledger", self.led)
            call("hunt", "record", "smoke-crawl", "--minutes", "10", "--ledger", self.led)
        wins = dry = 0
        for seed in range(40):
            code, out = call("hunt", "pick", "-n", "3", "--seed", str(seed), "--json", "--ledger", self.led)
            self.assertEqual(code, 0)
            picks = [p["strategy"] for p in json.loads(out)["picks"]]
            wins += "metamorphic" in picks
            dry += "smoke-crawl" in picks
        self.assertGreater(wins, 25)
        self.assertLess(dry, 3)

    def test_variant_and_report(self):
        call("hunt", "init", "site", "--kind", "web", "--ledger", self.led)
        call("hunt", "record", "boundary-values", "--minutes", "30", "--bugs", "4", "--title", "empty cart crashes", "--lesson", "zero qty", "--ledger", self.led)
        self.assertEqual(call("hunt", "variant", "zero-qty-everywhere", "--parent", "boundary-values", "--how", "qty 0 on every form", "--ledger", self.led)[0], 0)
        for _ in range(3):
            call("hunt", "record", "visual-diff", "--minutes", "5", "--ledger", self.led)
        code, out = call("hunt", "report", "--json", "--ledger", self.led)
        r = json.loads(out)
        self.assertEqual(r["strategies"][0]["strategy"], "boundary-values")
        self.assertEqual(r["strategies"][0]["bugs_per_hour"], 8.0)
        self.assertIn("visual-diff", r["dry"])
        self.assertIn("zero-qty-everywhere", r["untried"])
        self.assertEqual(r["bugs"], 1)

    def test_record_unknown_strategy(self):
        call("hunt", "init", "c", "--kind", "cli", "--ledger", self.led)
        self.assertEqual(call("hunt", "record", "nope", "--ledger", self.led)[0], 2)

    def test_areas_and_leads_reach_the_report(self):
        call("hunt", "init", "shop", "--kind", "web", "--ledger", self.led)
        self.assertIn("nobody can say what was not looked at", call("hunt", "report", "--ledger", self.led)[1])
        for args in (("cart", "--depth", "3"), ("cart", "--depth", "1"), ("refunds",), ("admin", "--why-not", "owner tests it")):
            self.assertEqual(call("hunt", "area", *args, "--ledger", self.led)[0], 0)
        self.assertEqual(call("hunt", "area", "cart", "--depth", "4", "--ledger", self.led)[0], 2)
        self.assertEqual(call("hunt", "lead", "total jumped once", "--ledger", self.led)[0], 0)
        self.assertEqual(call("hunt", "lead", "no such", "--is", "bug", "--ledger", self.led)[0], 2)
        self.assertEqual(call("hunt", "lead", "x", "--parent", "nope", "--ledger", self.led)[0], 2)
        self.assertEqual(call("hunt", "lead", "  ", "--ledger", self.led)[0], 2)
        out = call("hunt", "report", "--ledger", self.led)[1]
        for line in ("OPEN, seen and not explained: total jumped once", "rare, long or combined cases: cart", "NOT LOOKED AT: refunds\n", "left out on purpose: admin (owner tests it)"):
            self.assertIn(line, out)
        call("hunt", "area", "admin", "--depth", "1", "--ledger", self.led)  # looked at after all
        call("hunt", "lead", "total jumped once", "--is", "false", "--ledger", self.led)
        r = json.loads(call("hunt", "report", "--json", "--ledger", self.led)[1])
        self.assertEqual((r["open_leads"], r["left_out"], r["areas"]["admin"], r["areas"]["cart"]), ([], {}, 1, 3))



if __name__ == "__main__":
    unittest.main()
