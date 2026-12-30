# harvestwright: oa-soak https://github.com/marketcalls/openalgo tier - 2026-12-30
import contextlib
import io
import json
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import soak  # noqa: E402
import tw  # noqa: E402

SERVER = '''import socket, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
kind, port, kept, asked = sys.argv[1], int(sys.argv[2]), [], [0]
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        asked[0] += 1
        if kind == "files": kept.append(open(__file__))
        if kind == "memory": kept.append(bytearray(20000))
        if kind == "cache" and asked[0] <= 60: kept.append(open(__file__))
        if kind == "threads":
            t = threading.Thread(target=threading.Event().wait, daemon=True); t.start()
        if self.path == "/leak": kept.append(open(__file__))
        if kind == "dies" and asked[0] > 30: import os; os._exit(3)
        away = kind == "away"
        self.send_response(500 if kind == "broken" or self.path == "/bad" else 302 if away else 200)
        if away: self.send_header("Location", "http://example.invalid/")
        self.send_header("Content-Length", "2"); self.end_headers(); self.wfile.write(b"ok")
ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
'''


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Judge(unittest.TestCase):
    def test_what_rises_to_the_end_is_a_leak(self):
        self.assertEqual(soak.judge([10, 20, 30, 40, 50, 60, 70, 80, 90], 5), "LEAK")
        self.assertEqual(soak.judge([10, 12, 13, 15, 16, 18, 19, 21, 22], 5), "LEAK")  # one for every two blocks

    def test_what_stops_is_a_cache(self):
        self.assertEqual(soak.judge([10, 60, 110, 120, 120, 120, 120, 121, 120], 5), "LEVELS OFF")

    def test_nothing_happened(self):
        self.assertEqual(soak.judge([10] * 9, 5), "STEADY")
        self.assertEqual(soak.judge([10, 11, 9, 10, 12, 10, 11, 10, 13], 5), "STEADY")
        self.assertEqual(soak.judge([90, 80, 70, 60, 50, 40, 30, 20, 10], 5), "STEADY")

    def test_a_single_step_is_no_verdict(self):
        self.assertEqual(soak.judge([10, 10, 10, 10, 10, 10, 30, 30, 30], 5), "UNSURE")
        self.assertEqual(soak.judge([0, 100, 200, 300, 400, 410, 418, 424, 428], 5), "UNSURE")  # slowing down, not still

    def test_one_drop_does_not_hide_a_leak(self):
        mb = [round(v * 1048576) for v in (27.6, 27.8, 29.3, 29.9, 30.5, 31.1, 28.9, 29.4, 30.2)]  # keeps 1.5 KB a request
        self.assertEqual(soak.judge(mb, soak.FLOOR["memory"]), "LEAK")
        kb = [22876, 22876, 22876, 23904, 23904, 24928, 21836, 21836, 22864]  # 1 KB a request, handed out 1 MB at a time
        self.assertEqual(soak.judge([v * 1024 for v in kb], soak.FLOOR["memory"]), "UNSURE")
        self.assertEqual(soak.judge([v * 1024 for v in (25168, 25168, 25168, 25168, 25168, 25168, 22144, 22144, 22144)],
                                    soak.FLOOR["memory"]), "STEADY")

    def test_garbage_is_no_leak(self):
        mb = [round(v * 1048576) for v in (25.5, 28.3, 30.7, 27.3, 29.7, 26.6, 29.2, 30.8, 24.3)]  # reference cycles
        self.assertEqual(soak.judge(mb, soak.FLOOR["memory"]), "LEVELS OFF")

    def report(self, program, memory, handles):
        rows = [{"handles": h, "memory": m * 1048576, "threads": 1, "programs": 1, "program": program, "others": []} for h, m in zip(handles, memory)]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            return soak.report(rows, 900, {}, False, False), out.getvalue()

    def test_memory_is_judged_for_python_alone(self):
        up, flat = list(range(30, 39)), [10] * 9
        for program in ("python.exe", "python3.12", "Python"):
            code, out = self.report(program, up, flat)
            self.assertEqual(code, 1, out)
            self.assertIn("LEAK       memory", out)
        for program in ("node.exe", "java", ""):
            code, out = self.report(program, up, flat)
            self.assertEqual(code, 0, out)
            self.assertIn("NOT JUDGED memory: 30.0 MB -> 38.0 MB", out)
            self.assertIn("proves nothing either way", out)
            self.assertEqual(self.report(program, up, [h * 3 for h in up])[0], 1)  # its handles still are


class Soak(unittest.TestCase):
    def setUp(self):
        self.addCleanup(setattr, soak, "SETTLE", soak.SETTLE)
        soak.SETTLE = 0.1
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True) if sys.version_info >= (3, 10) else tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.app = Path(self.tmp.name) / "app.py"
        self.app.write_text(SERVER, encoding="utf-8")

    def soak(self, kind, *more, n=360, url=True):
        port = free_port()
        out, err = io.StringIO(), io.StringIO()
        address = ["--url", f"http://127.0.0.1:{port}/"] if url else []
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = tw.main(["soak", "--server", f'"{sys.executable}" "{self.app}" {kind} {port}', "--port", str(port), *address,
                            "-n", str(n), *[m.replace("PORT", str(port)) for m in more]])
        self.assertFalse(tw._port_open(port), "the server was left behind")
        return code, out.getvalue(), err.getvalue()

    def verdicts(self, kind, *more, n=360):
        code, out, _ = self.soak(kind, "--json", *more, n=n)
        d = json.loads(out)
        self.assertEqual(code, d["exit"])
        return code, {k: v["verdict"] for k, v in d["verdicts"].items()}, d

    def test_a_clean_server(self):
        code, v, d = self.verdicts("clean")
        self.assertEqual((code, v["handles"], v["threads"]), (0, "STEADY", "STEADY"), d)
        self.assertEqual((d["requests"], d["failed"]), (360, 0))
        self.assertTrue(d["program"].lower().startswith("python"), d["program"])  # not the shell around it
        self.assertEqual(d["unseen_per_request"], {"handles": 0.0312, "memory": 6553.6, "threads": 0.0187})

    def test_open_files(self):
        code, v, d = self.verdicts("files")
        self.assertEqual((code, v["handles"]), (1, "LEAK"), d)
        self.assertAlmostEqual(d["verdicts"]["handles"]["per_request"], 1, delta=0.1)

    def test_memory(self):
        code, v, d = self.verdicts("memory")
        self.assertEqual((code, v["memory"], v["handles"]), (1, "LEAK", "STEADY"), d)
        self.assertAlmostEqual(d["verdicts"]["memory"]["per_request"], 20000, delta=6000)

    @unittest.skipIf(sys.platform == "darwin", "threads are not counted there")
    def test_threads(self):
        code, v, d = self.verdicts("threads")
        self.assertEqual((code, v["threads"]), (1, "LEAK"), d)

    def test_a_cache_that_fills_is_no_leak(self):
        _, v, d = self.verdicts("cache")
        self.assertEqual(v["handles"], "LEVELS OFF", d)  # 40 requests warm it up, the next 20 fill it

    def test_a_page_of_errors_proves_nothing(self):
        code, out, _ = self.soak("broken", n=90)
        self.assertEqual(code, 2, out)
        self.assertIn("90 failed: HTTP 500 x90", out)
        self.assertIn("says nothing about the page you meant", out)
        code, out, _ = self.soak("broken", "--errors-ok", n=90)
        self.assertEqual(code, 0, out)
        self.assertIn("Too small to see with -n 90: 0.125 handles, 25.60 KB or 0.075 threads", out)

    def test_every_address_is_asked(self):
        code, out, _ = self.soak("clean", *[x for i in range(8) for x in ("--url", f"http://127.0.0.1:PORT/{i}")],
                                 "--url", "http://127.0.0.1:PORT/leak", "--json", n=360)
        d = json.loads(out)
        self.assertEqual(d["samples"][-1]["handles"] - d["samples"][0]["handles"], 32, d)  # 40 in each of 8 blocks, one in 10 of them
        self.assertEqual((code, d["verdicts"]["handles"]["verdict"]), (1, "LEAK"))

    def test_too_few_requests_are_no_pass(self):
        code, out, _ = self.soak("files", n=9)
        self.assertEqual(code, 2, out)
        self.assertIn("Too small to see with -n 9: 1.25 handles", out)
        self.assertIn("Too few requests for any verdict", out)
        code, out, _ = self.soak("clean", "--url", "http://127.0.0.1:PORT/leak", n=90)
        self.assertIn("0.25 handles", out)
        self.assertIn("to one of the pages", out)

    def test_one_address_that_always_fails(self):
        code, out, _ = self.soak("clean", "--url", "http://127.0.0.1:PORT/bad", n=90)
        self.assertEqual(code, 2, out)
        self.assertIn("/bad x45", out)
        self.assertIn("says nothing about the page you meant", out)

    def test_a_server_that_prints(self):
        self.app.write_text(SERVER.replace("def log_message(self, *a): pass", "def log_message(self, *a): print('hello', flush=True)"),
                            encoding="utf-8")
        r = subprocess.run([sys.executable, str(Path(tw.__file__)), "soak", "--server", f'"{sys.executable}" "{self.app}" clean {(p := free_port())}',
                            "--port", str(p), "--url", f"http://127.0.0.1:{p}/", "-n", "9", "--json"], capture_output=True, text=True)
        self.assertEqual(json.loads(r.stdout)["requests"], 9)
        self.assertIn("hello", r.stderr)

    def test_the_shell_is_not_counted(self):
        table = {1: (0, 1, "cmd.exe"), 2: (1, 4, "python.exe"), 3: (2, 9, "node.exe")}
        seen = {1: {"handles": 100, "memory": 7}, 2: {"handles": 10, "memory": 20}, 3: {"handles": 1, "memory": 500}}
        with mock.patch.object(soak, "_processes", return_value=table), \
                mock.patch.object(soak, "_windows" if sys.platform == "win32" else "_unix", side_effect=lambda pids: {p: dict(seen[p]) for p in pids}):
            self.assertEqual(soak.sample(1), {"handles": 11, "memory": 20, "threads": 13, "programs": 2, "program": "python.exe",
                                              "others": ["node.exe"]})
            self.assertEqual(soak.sample(3)["program"], "node.exe")
            table.pop(2)
            self.assertEqual(soak.sample(1)["handles"], 100)  # a shell alone is the program

    def test_a_process_that_is_gone(self):
        p = subprocess.Popen([sys.executable, "-c", "pass"])
        p.wait()
        start = time.monotonic()
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(tw.main(["soak", "--pid", str(p.pid), "--url", f"http://127.0.0.1:{free_port()}/", "-n", "900"]), 2)
        self.assertIn("the server went away", err.getvalue())
        self.assertLess(time.monotonic() - start, 30)

    def test_a_server_that_dies(self):
        code, out, err = self.soak("dies", n=90)
        self.assertEqual((code, out), (2, ""))
        self.assertIn("the server went away", err)

    def test_a_redirect_is_not_followed(self):
        code, _, d = self.verdicts("away", n=90)
        self.assertEqual((code, d["failed"]), (0, 0), d)

    def test_a_command_that_asks(self):
        ask = Path(self.tmp.name) / "ask.py"
        ask.write_text("import sys, urllib.request\nurllib.request.urlopen(sys.argv[1]).read()\n", encoding="utf-8")
        code, out, err = self.soak("files", "--cmd", f'"{sys.executable}" "{ask}" http://127.0.0.1:PORT/', "--json", n=90, url=False)
        self.assertEqual(code, 1, out + err)
        self.assertEqual(json.loads(out)["verdicts"]["handles"]["verdict"], "LEAK")

    def test_no_verdict_when_the_time_is_up(self):
        code, out, err = self.soak("clean", "--timeout", "1", n=90000)
        self.assertEqual((code, out), (3, ""))
        self.assertIn("no verdict", err)

    def test_a_server_that_runs_already(self):
        port = free_port()
        p = subprocess.Popen([sys.executable, str(self.app), "files", str(port)])
        try:
            while not tw._port_open(port):
                self.assertIsNone(p.poll())
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = tw.main(["soak", "--pid", str(p.pid), "--url", f"http://127.0.0.1:{port}/", "-n", "90"])
            self.assertEqual(code, 1, out.getvalue())
            self.assertIsNone(p.poll(), "a server that soak did not start keeps running")
        finally:
            p.kill()
            p.wait()

    @unittest.skipIf(sys.platform == "win32", "Windows ends a server without asking it")
    def test_a_server_that_will_not_stop(self):
        port = free_port()
        self.app.write_text("import signal\nsignal.signal(signal.SIGTERM, signal.SIG_IGN)\n" + SERVER, encoding="utf-8")
        p = tw._start_server(f'"{sys.executable}" "{self.app}" clean {port}; true')
        self.addCleanup(subprocess.run, ['pkill', '-9', '-f', str(self.app)])
        while not tw._port_open(port):
            self.assertIsNone(p.poll())
        tw._kill_tree(p)
        self.assertFalse(tw._port_open(port), "the server was left behind")

    def test_what_it_refuses(self):
        for argv, says in ((["--url", "http://127.0.0.1:1/"], "--server"),
                           (["--pid", "1", "--server", "x", "--port", "1", "--url", "http://127.0.0.1:1/"], "--server"),
                           (["--pid", "1"], "--url"), (["--server", "x", "--url", "http://127.0.0.1:1/"], "--port"),
                           (["--pid", "1", "--url", "http://example.com/"], "not this computer"),
                           (["--pid", "1", "--url", "file:///etc/passwd"], "full address"),
                           (["--pid", "1", "--url", "http://127.0.0.1:1/", "-n", "0"], "-n must be"),
                           (["--pid", "1", "--url", "http://127.0.0.1:1/", "--url", "http://127.0.0.1:1/a", "-n", "17"], "for each --url"),
                           (["--server", "x", "--port", "2", "--url", "http://127.0.0.1:1/"], "no --url goes to port 2"),
                           (["--pid", "1", "--url", "http://127.0.0.1:1/", "--timeout", "0"], "--timeout")):
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(tw.main(["soak", *argv]), 2, argv)
            self.assertIn(says, err.getvalue())


if __name__ == "__main__":
    unittest.main()
