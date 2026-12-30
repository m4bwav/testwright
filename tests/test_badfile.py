import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import badfile  # noqa: E402
import tw  # noqa: E402

GOOD = json.dumps({"items": ["alpha", "bravo", "charlie", "delta", "echo"], "owner": "ada"}, indent=1) + "\n"
FORGETS = """import json, sys
try: d = json.load(open(sys.argv[1], encoding="utf-8"))
except Exception: d = {"items": [], "owner": ""}
d["items"].append("foxtrot"); print(len(d["items"]) > 0)
open(sys.argv[1], "w", encoding="utf-8").write(json.dumps(d))
"""
CAREFUL = """import json, sys
try: d = json.loads(open(sys.argv[1], encoding="utf-8-sig").read()); d["items"].append("foxtrot")
except FileNotFoundError: d = {"items": ["foxtrot"]}
except (ValueError, TypeError, OSError) as e: sys.exit("cannot read it: " + type(e).__name__)
try: open(sys.argv[1], "w", encoding="utf-8").write(json.dumps(d))
except OSError as e: sys.exit("cannot write it")
print("saved")
"""
APPENDS = "import sys\nopen(sys.argv[1], 'a').write('zulu,26\\n')\nprint('added')\n"


class BadFile(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.file = self.dir / "store.json"
        self.file.write_text(GOOD, encoding="utf-8", newline="\n") if sys.version_info >= (3, 10) else self.file.write_bytes(GOOD.encode())

    def go(self, app, *args, file=None, cmd=None):
        """(exit code, {case: row}, what was printed)"""
        (self.dir / "app.py").write_text(app, encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = tw.main(["badfile", str(file or self.file), "--cmd", cmd or f'"{sys.executable}" "{self.dir / "app.py"}" "{{}}"', *args])
        text = out.getvalue()
        return code, {r["case"]: r for r in json.loads(text)["cases"]} if "--json" in args and text else {}, text + err.getvalue()

    def verdicts(self, app, **kw):
        code, rows, _ = self.go(app, "--json", **kw)
        return code, {name: r["verdict"] for name, r in rows.items()}

    def test_a_program_that_starts_anew_loses_what_was_left(self):
        code, v = self.verdicts(FORGETS)
        self.assertEqual(code, 1)
        self.assertEqual({n for n, x in v.items() if x == "LOST"}, {"cut off", "UTF-16", "byte order mark"})
        self.assertEqual((v["missing"], v["empty"], v["zero bytes"], v["other line ends"]), ("ok", "quiet", "quiet", "ok"))
        self.assertEqual(self.file.read_bytes(), GOOD.encode())             # the file itself is never touched

    def test_what_a_new_file_holds_anyway_proves_nothing(self):
        self.file.write_text(json.dumps({"version": "one", "settings": {"colour": "red", "limit": "none", "theme": "dark"}, "people": ["alpha"]}), encoding="utf-8")
        app = FORGETS.replace('{"items": [], "owner": ""}', '{"version": "one", "settings": {"colour": "red", "limit": "none", "theme": "dark"}, "people": []}').replace('"items"', '"people"')
        self.assertEqual(self.verdicts(app)[1]["UTF-16"], "LOST")

    def test_a_copy_set_aside_is_no_loss(self):
        code, v = self.verdicts(FORGETS.replace("except Exception: d", "except Exception:\n    import shutil; shutil.copy(sys.argv[1], sys.argv[1] + '.bad'); d"))
        self.assertNotIn("LOST", v.values())

    def test_the_copy_set_aside_is_named(self):
        app = FORGETS.replace("except Exception: d", "except Exception:\n    import shutil; shutil.copy(sys.argv[1], sys.argv[1] + '.bad'); SAY; d")
        rows = self.go(app.replace("SAY", "pass"), "--json", "--only", "UTF-16", "byte order mark")[1]
        self.assertEqual({r["verdict"] for r in rows.values()}, {"quiet"})
        self.assertIn("left the old content beside it", rows["UTF-16"]["why"])
        rows = self.go(app.replace("SAY", "print('unreadable, set aside')"), "--json", "--only", "UTF-16")[1]
        self.assertNotEqual(rows["UTF-16"]["verdict"], "quiet")

    def test_one_row_that_goes_missing(self):
        f = self.dir / "rows.csv"
        f.write_bytes(b"alpha,1\nbravo,2\ncharlie,3\ndelta,4\n")
        app = """import sys
rows = [r for r in open(sys.argv[1], encoding="utf-8", errors="replace").read().splitlines() if r.isascii()]
open(sys.argv[1], "w", encoding="utf-8").write("\\n".join(rows + ["zulu,26"]) + "\\n"); print("added")
"""
        code, rows, text = self.go(app, "--json", file=f)
        self.assertEqual((code, rows["byte order mark"]["verdict"], rows["other line ends"]["verdict"]), (1, "LOST", "ok"), text)
        self.assertIn("1 of 4 words", rows["byte order mark"]["why"])
        self.assertIn("alpha", rows["byte order mark"]["why"])

    def test_the_real_file_is_out_of_reach(self):
        home = self.dir / "home"
        home.mkdir()
        f = home / "s.json"
        f.write_text(GOOD, encoding="utf-8")
        before = f.read_bytes()
        for path in {str(f), str(f).replace("\\", "/"), str(f).upper() if os.name == "nt" else str(f)}:
            code, _, text = self.go(FORGETS, "--dir", str(home), file=f, cmd=f'"{sys.executable}" "{self.dir / "app.py"}" "{path}"')
            self.assertEqual((code, f.read_bytes()), (2, before))
            self.assertIn("itself", text)
        app = f"import json, sys\np = r'{f}'\nd = json.load(open(p)); d['items'].append('x'); open(p, 'w').write(json.dumps(d)); print('ok')"
        code, _, text = self.go(app, "--dir", str(home), file=f, cmd=f'"{sys.executable}" "{self.dir / "app.py"}"')
        self.assertEqual((code, json.loads(f.read_text(encoding="utf-8"))["items"].count("x")), (2, 1))
        self.assertIn("Undo that one run", text)

    def test_a_careful_program_passes_every_case(self):
        code, rows, text = self.go(CAREFUL, "--json")
        self.assertEqual((code, {r["verdict"] for r in rows.values()}), (0, {"ok"}), text)
        self.assertEqual(len(rows), 13)

    def test_a_crash_and_the_line_that_names_it(self):
        code, rows, _ = self.go("import json, sys\nprint(json.load(open(sys.argv[1]))['owner'])", "--json")
        self.assertEqual((code, rows["empty"]["verdict"], rows["null"]["verdict"], rows["missing"]["verdict"]), (1, "CRASH", "CRASH", "trace"))
        self.assertIn("TypeError", rows["null"]["why"])

    def test_a_line_glued_to_the_last_one(self):
        f = self.dir / "rows.csv"
        f.write_bytes(b"name,number\nalpha,1\nbravo,2\n")
        code, v = self.verdicts(APPENDS, file=f)
        self.assertEqual((code, v["no last line end"], v["cut off"], v["UTF-16"], v["other line ends"]), (1, "SPOILS", "SPOILS", "SPOILS", "ok"))
        self.assertNotIn("other shape", v)
        code, v = self.verdicts("import sys\nb = open(sys.argv[1], 'rb').read()\nopen(sys.argv[1], 'ab').write((b'' if b.endswith(b'\\n') else b'\\n') + b'zulu,26\\n')\nprint('added')", file=f)
        self.assertEqual((v["no last line end"], v["cut off"]), ("ok", "quiet"))

    def test_saved_nothing_and_said_nothing(self):
        app = FORGETS.replace('open(sys.argv[1], "w"', 'import contextlib\nwith contextlib.suppress(OSError): open(sys.argv[1], "w"')
        self.assertEqual(self.go(app, "--json", "--only", "read-only")[1]["read-only"]["verdict"], "UNSAVED")

    def test_another_answer_from_the_same_content(self):
        app = "import sys\nb = open(sys.argv[1], 'rb').read()\nprint('crlf' if b'\\r' in b else 'lf')"
        code, rows, _ = self.go(app, "--json", "--only", "other line ends", "byte order mark")
        self.assertEqual((code, rows["other line ends"]["verdict"], rows["other line ends"]["why"], rows["byte order mark"]["verdict"]), (1, "OTHER", "crlf", "ok"))

    def test_a_hang_is_ended(self):
        app = "import sys, time\nif not open(sys.argv[1], 'rb').read(): time.sleep(60)\nprint('done')"
        code, rows, _ = self.go(app, "--json", "--only", "empty", "--timeout", "3")
        self.assertEqual((code, rows["empty"]["verdict"]), (1, "HANGS"))

    def test_ids_and_times_are_no_other_answer(self):
        code, v = self.verdicts("import sys, uuid\nopen(sys.argv[1], 'rb').read()\nprint('id 1' + uuid.uuid4().hex)")
        self.assertNotIn("OTHER", v.values())
        code, v = self.verdicts("import sys\nprint(len(open(sys.argv[1], 'rb').read()), 'bytes')")
        self.assertNotIn("OTHER", v.values())

    def test_a_command_that_reads_something_else(self):
        code, _, text = self.go("print('hello')")
        self.assertEqual(code, 2)
        self.assertIn("does not read this one", text)
        self.assertEqual(self.go("print('hello')", "--json")[0], 2)
        code, _, text = self.go("import sys; sys.exit('unknown option --x')")
        self.assertIn("note: on the good file the command ends with 1 as well: unknown option --x", text)

    def test_a_folder_that_holds_the_file(self):
        home = self.dir / "home"
        (home / "sub").mkdir(parents=True)
        (home / "sub" / "s.json").write_text(GOOD, encoding="utf-8")
        (home / "name.txt").write_text("beside it", encoding="utf-8")
        app = "import json, sys\nfrom pathlib import Path\nh = Path(sys.argv[1]); print((h / 'name.txt').read_text(), json.loads((h / 'sub/s.json').read_text(encoding='utf-8'))['owner'], Path.cwd() == h)"
        code, rows, text = self.go(app, "--dir", str(home), "--only", "read-only", "null", file="sub/s.json", cmd=f'"{sys.executable}" "{self.dir / "app.py"}" "{{dir}}"')
        self.assertEqual(code, 1, text)
        self.assertRegex(text, r"ok +read-only")
        self.assertRegex(text, r"CRASH +null")

    def test_what_it_refuses(self):
        for args, words, file in ((["--only", "nonsense"], "no case nonsense; there are: missing, empty", None), ([], "no file", self.dir / "none.json"),
                                  (["--timeout", "0"], "more than 0", None), (["--dir", str(self.dir / "home")], "is not in --dir", None)):
            code, _, text = self.go(CAREFUL, *args, file=file)
            self.assertEqual(code, 2)
            self.assertIn(words, text)
        self.assertIn("put {} in --cmd", self.go(CAREFUL, cmd="echo hi")[2])
        (self.dir / "nothing").write_bytes(b"")
        self.assertIn("is empty", self.go(CAREFUL, file=self.dir / "nothing")[2])
        self.assertIn("crashes on the good file", self.go("raise SystemError('x')")[2])
        self.assertIn("does not end on the good file", self.go("import time; time.sleep(60)", "--timeout", "1")[2])

    def test_the_cases_of_a_file_that_is_no_text(self):
        names = [c[0] for c in badfile.cases(b"\x89PNG\0\x01\x02" * 20)]
        self.assertEqual(names, ["missing", "empty", "cut off", "zero bytes", "noise", "read-only", "no access"])
        self.assertEqual({c[0]: c[2] for c in badfile.cases(b"[1]\r\n")}["other line ends"], b"[1]\n")
        self.assertEqual({c[0]: c[2] for c in badfile.cases(b"[1]")}["other shape"], b"{}")


if __name__ == "__main__":
    unittest.main()
