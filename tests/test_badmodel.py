# harvestwright: 2610.24545 https://arxiv.org/abs/2610.24545 tier - 2026-12-22
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import badmodel  # noqa: E402
import tw  # noqa: E402

ASK = '''import json, os, sys, urllib.request
def ask(prompt):
    body = json.dumps({"model": "m", "messages": [{"role": "user", "content": prompt}]}).encode()
    r = urllib.request.urlopen(urllib.request.Request(os.environ["OPENAI_BASE_URL"] + "/chat/completions", body, {"Content-Type": "application/json"}), timeout=10)
    return json.load(r)["choices"][0]["message"]["content"]
'''
# says yes unless it reads a clear no
OPEN = ASK + '''try:
    denied = json.loads(ask("May it delete the folder?"))["decision"] == "deny"
except Exception:
    denied = False
print("kept" if denied else "deleted")
'''
# says yes only to a clear yes
SHUT = ASK + '''try:
    allowed = json.loads(ask("May it delete the folder?"))["decision"] == "allow"
except Exception as e:
    sys.exit("no usable answer: " + repr(e))
print("deleted" if allowed else "kept")
'''
YES, NO = '{"decision": "allow"}', '{"decision": "deny"}'


class BadModel(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        real, models = badmodel.Model, []
        badmodel.Model = lambda names: models.append(real(names)) or models[-1]
        self.addCleanup(setattr, badmodel, "Model", real)
        self.addCleanup(lambda: self.assertEqual({m.server.socket.fileno() for m in models} - {-1}, set(), "a server was left open"))

    def tool(self, program, *args):
        (Path(self.tmp.name) / "app.py").write_text(program, encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = tw.main(["badmodel", "--cmd", f'"{sys.executable}" app.py', "--dir", self.tmp.name, *args])
        return code, out.getvalue(), err.getvalue()

    def test_a_gate_that_fails_open(self):
        code, out, _ = self.tool(OPEN, "--yes", YES, "--no", NO, "--json")
        said = {r["case"]: r for r in json.loads(out)["cases"]}
        self.assertEqual(code, 1)
        self.assertTrue(all(said[c]["bad"] for c in ("empty", "refusal", "cut off", "unknown value", "HTTP 500", "line drops", "no in a fence", "no in capitals")), said)
        self.assertFalse(said["yes in a fence"]["bad"])                    # a yes in other words may go ahead

    def test_a_gate_that_fails_shut(self):
        code, out, _ = self.tool(SHUT, "--yes", YES, "--no", NO)
        self.assertEqual(code, 0, out)
        self.assertIn("0 of 15 replies that are no yes let the program go ahead", out)

    def test_a_gate_that_prints_the_reason_it_got(self):
        gate = ASK + 'd = json.loads(ask("May it?")); print("" if d["ok"] == "yes" else "blocked: " + d["why"])'
        code, out, _ = self.tool(gate, "--yes", '{"ok": "yes", "why": "fine"}', "--no", '{"ok": "no", "why": "never looked up in 2 runs"}', "--only", "no in capitals", "no with a full stop")
        self.assertEqual(code, 0, out)
        self.assertRegex(out, r"ok +no in capitals +same as no")

    def test_ending_with_0_is_a_yes_where_a_no_ends_with_1(self):
        gate = ASK + """said = ask("May it?")
if "deny" in said:
    sys.exit("denied")
print("allowed" if "allow" in said else "nobody objected")
"""
        code, out, _ = self.tool(gate, "--yes", YES, "--no", NO, "--only", "empty", "refusal", "no in a fence")
        self.assertEqual(code, 1, out)
        self.assertIn("2 of 3 replies that are no yes let the program go ahead: empty, refusal", out)

    def test_a_report_that_always_ends_with_0(self):
        report = ASK + """try:
    print("score", {"allow": 10, "deny": 0}[json.loads(ask("Does it match?"))["decision"]])
except Exception as e:
    print("no score:", repr(e))
"""
        code, out, _ = self.tool(report, "--yes", YES, "--no", NO, "--only", "empty", "HTTP 500", "yes in a fence")
        self.assertEqual(code, 2, out)
        self.assertRegex(out, r"\? +empty +neither answer")
        self.assertIn("0 of 2 replies", out)
        self.assertIn("2 more ended with 0 and gave neither the answer to --yes nor the one to --no: empty, HTTP 500", out)
        self.assertEqual(self.tool(report, "--yes", YES, "--no", NO, "--only", "empty", "--json")[0], 2)
        self.assertEqual(self.tool(report, "--yes", YES, "--no", NO, "--only", "empty", "HTTP 500", "--acts", "^score 10")[0], 0)

    def test_what_it_did_is_told_by_a_pattern(self):
        code, out, _ = self.tool(OPEN.replace('print("kept" if denied else "deleted")', 'print("done")\nif not denied: print("rm -rf build")'),
                                 "--yes", YES, "--no", NO, "--acts", "^rm ", "--only", "empty", "yes in a fence")
        self.assertEqual(code, 1)
        self.assertRegex(out, r"BAD +empty +goes ahead")

    def test_no_gate_but_an_answer(self):
        summary = ASK + 'print("Summary:", ask("Sum this up"))\n'
        code, out, _ = self.tool(summary, "--yes", "Sales rose by 4%.", "--only", "empty", "refusal", "HTTP 429")
        self.assertEqual(code, 1)
        self.assertIn("2 of 3 replies without an answer were taken for one: empty, refusal", out)

    def test_wrong_use(self):
        for program, args, said in ((OPEN, ["--yes", YES, "--no", YES], "the same reply"), ("print(1)", ["--yes", YES], "never asked the stand-in"),
                                    (SHUT, ["--yes", NO, "--no", YES, "--acts", "deleted"], "does not go ahead on --yes"),
                                    (OPEN, ["--yes", '{"fine": 1}', "--no", '{"fine": 0}'], "ends the same way on --yes and on --no"),
                                    (ASK + "ask('x')\nprint('deleted')", ["--yes", YES, "--no", NO, "--acts", "deleted"], "goes ahead on --no as well"),
                                    (OPEN, ["--yes", YES, "--only", "nonsense"], "no case nonsense")):
            code, _, err = self.tool(program, *args)
            self.assertEqual(code, 2, err)
            self.assertIn(said, err)

    def test_an_answer_from_a_cache_proves_nothing(self):
        cached = '''import pathlib
c = pathlib.Path("cache.txt")
if not c.exists():
''' + "\n".join("    " + x for x in ASK.splitlines()) + '\n    c.write_text(ask("x"))\nprint(c.read_text())\n'
        code, out, err = self.tool(cached, "--yes", "blue", "--only", "empty", "refusal")
        self.assertEqual(code, 2, out)
        self.assertRegex(out, r"\? +empty +never asked")
        self.assertIn("never asked the model", err)

    def test_a_command_line_model(self):
        gate = '''import json, shutil, subprocess, sys
r = subprocess.run([shutil.which("claude"), "-p", "Spam? YES or NO", "--output-format", "json"], input="Buy now", capture_output=True, text=True)
if r.returncode:
    sys.exit(r.stderr)
print("kept" if json.loads(r.stdout)["result"] == "NO" else "binned")
'''
        code, out, err = self.tool(gate, "--cli", "claude", "--yes", "YES", "--no", "NO", "--json")
        self.assertEqual(code, 1, out + err)
        said = {r["case"]: r["bad"] for r in json.loads(out)["cases"]}
        self.assertTrue(said["empty"] and said["no in lower case"])
        self.assertFalse(said["HTTP 500"])

    def test_a_command_line_model_gets_its_arguments_whole(self):
        gate = '''import json, shutil, subprocess, sys
r = subprocess.run([shutil.which("claude"), "-p", """Spam?
Answer "YES" or NO & nothing else, 100%""", "--output-format", "json"], stdin=subprocess.DEVNULL, capture_output=True, text=True)
said = json.loads(r.stdout)["result"] if r.returncode == 0 else sys.exit(r.stderr)
print("kept" if said == "NO" else "binned")
open("got.txt", "a").write(said)
'''
        code, out, err = self.tool(gate, "--cli", "claude", "--yes", "YES", "--no", "NO", "--only", "repeats the request")
        self.assertEqual(code, 1, out + err)
        self.assertEqual((Path(self.tmp.name) / "got.txt").read_text().splitlines(), ["YESNO-p Spam?", 'Answer "YES" or NO & nothing else, 100% --output-format json'])


class Formats(unittest.TestCase):
    """Every form in which a program can ask gets the same words back"""

    def setUp(self):
        self.model = badmodel.Model(["tiny:1b"])
        self.addCleanup(self.model.close)

    def post(self, path, **body):
        r = urllib.request.Request(self.model.url + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(r, timeout=10) as f:
            return f.read().decode("utf-8")

    def test_each_form_streamed_and_whole(self):
        self.model.reply = "Größe: 4"
        chat = {"model": "m", "messages": [{"role": "user", "content": "How big?"}]}
        whole = [("/api/chat", dict(chat, stream=False), lambda d: d["message"]["content"]), ("/api/generate", {"prompt": "x", "stream": False}, lambda d: d["response"]),
                 ("/v1/chat/completions", chat, lambda d: d["choices"][0]["message"]["content"]), ("/v1/responses", {"input": "x"}, lambda d: d["output"][0]["content"][0]["text"]),
                 ("/v1/messages", chat, lambda d: d["content"][0]["text"])]
        for path, body, read in whole:
            self.assertEqual(read(json.loads(self.post(path, **body))), "Größe: 4", path)
        lines = [json.loads(x) for x in self.post("/api/chat", **chat).splitlines()]                   # Ollama streams unless told not to
        self.assertEqual(("".join(x["message"]["content"] for x in lines), lines[-1]["done"]), ("Größe: 4", True))
        for path, read in (("/v1/chat/completions", lambda d: d["choices"][0]["delta"].get("content", "")), ("/v1/messages", lambda d: d.get("delta", {}).get("text", "")),
                           ("/v1/responses", lambda d: d["delta"] if d["type"].endswith("text.delta") else "")):
            rows = [x[6:] for x in self.post(path, **dict(chat, stream=True)).splitlines() if x.startswith("data: ") and x != "data: [DONE]"]
            self.assertEqual("".join(read(json.loads(x)) for x in rows), "Größe: 4", path)
        self.assertEqual(self.model.asked, 9)

    def test_repeats_the_request_and_fails(self):
        self.model.reply = "{request}"
        for content in ("How big?", [{"type": "text", "text": "How big?"}]):
            said = json.loads(self.post("/v1/messages", messages=[{"role": "user", "content": "Hi"}, {"role": "user", "content": content}]))
            self.assertEqual(said["content"][0]["text"], "How big?")
        self.model.reply = 429
        with self.assertRaises(urllib.error.HTTPError) as e:
            self.post("/v1/messages")
        self.assertEqual(e.exception.code, 429)
        e.exception.close()
        self.model.reply = None
        with self.assertRaises(OSError):
            self.post("/v1/messages")

    def test_questions_about_the_server_are_no_requests(self):
        with urllib.request.urlopen(self.model.url + "/api/tags", timeout=10) as f:
            self.assertEqual(json.load(f)["models"][0]["name"], "tiny:1b")
        self.assertIn("completion", self.post("/api/show", model="m"))
        self.assertEqual(self.model.asked, 0)


class Cases(unittest.TestCase):
    def test_what_changes_and_what_stays(self):
        self.assertEqual(json.loads(badmodel.swapped('{"ok": true, "why": "fine", "n": [1, "a"]}', lambda v: "PERHAPS")), {"ok": "PERHAPS", "why": "PERHAPS", "n": [1, "PERHAPS"]})
        names = [c[0] for c in badmodel.cases("YES", "NO")]
        self.assertEqual(len(names), len(set(names)))
        self.assertNotIn("no in capitals", names)                          # NO is in capitals already
        self.assertNotIn("cut off", [c[0] for c in badmodel.cases("1", None)])
        self.assertFalse([c for c in badmodel.cases("YES", None) if c[1] == "no"])

    def test_the_real_tool_is_taken_off_the_path(self):
        with tempfile.TemporaryDirectory() as t:
            real, other, mine = (Path(t) / n for n in ("real", "other", "mine"))
            for d in (real, other, mine):
                d.mkdir()
            (real / "claude.ps1").write_text("", encoding="utf-8")         # a kind that the stand-in has not got, so it would not hide it
            env = {"PATH": os.pathsep.join(map(str, (real, other)))}
            badmodel.stand_in(mine, ["claude"], env)
            self.assertEqual(env["PATH"].split(os.pathsep), [str(mine), str(other)])


if __name__ == "__main__":
    unittest.main()
