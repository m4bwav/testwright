"""TW api against a small server that is sound, and against the same server with one fault at a time."""
import io
import json
import os
import re
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock
from urllib.parse import unquote

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import api  # noqa: E402
import tw  # noqa: E402

USERS = {"Bearer aaaaaaaaaaaaaaaa": "ann", "Bearer bbbbbbbbbbbbbbbb": "bob"}


class Notes(BaseHTTPRequestHandler):
    """Notes with an owner. self.server.faults switches one thing off each."""
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def send(self, status, data=None, kind="application/json", to=None):
        raw = b"" if data is None else data.encode() if isinstance(data, str) else json.dumps(data).encode()
        self.send_response(status)
        if to:
            self.send_header("Location", to)
        self.send_header("Content-Type", kind); self.send_header("Content-Length", str(len(raw)))
        self.end_headers(); self.wfile.write(raw)

    def go(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        faults, notes, verb = self.server.faults, self.server.notes, self.command
        if "crash" in faults and b'"text": null' in raw:
            self.close_connection = True
            return self.connection.close()
        if "die" in faults and self.server.count > 60:
            self.server.socket.close(); self.server.server_close()
            self.close_connection = True
            return self.connection.close()
        if "busy" in faults and self.server.count % 9 == 5:
            self.server.count += 1
            return self.send(503, {})
        if "slow down" in faults and self.server.count > 40:
            return self.send(429, {})
        self.server.count += 1
        token = self.headers.get("Authorization", "")
        me = USERS.get(token) or ("ann" if "unsigned" in faults and token.startswith("Bearer aaaaa") else None)
        view = re.fullmatch(r"/view/(\w+)", self.path)
        if view and view[1].isdigit() and int(view[1]) in notes:
            n = notes[int(view[1])]
            return self.send(200, "<h1>%s</h1><p>%s" % (escape(n["title"]), n["text"] if "raw" in faults else escape(n["text"])), "text/html")
        if "close" in faults:
            self.close_connection = True  # without saying so
        if self.path == "/all":
            return self.send(200, {"last": self.server.last, "all": list(notes.values())})
        if self.path == "/login":
            return self.send(200, {"note": {"title": "log in"}})
        if "redirect" in faults:
            if not me:
                return self.send(302, to="/login")
            if not self.path.endswith("/"):
                return self.send(307, to=self.path + "/")
            self.path = self.path.rstrip("/")
        if "cookie" in faults:
            me = {"aaaaaaaaaaaa": "ann", "bbbbbbbbbbbb": "bob"}.get((re.search(r"sess=(\w+)", self.headers.get("Cookie", "")) or [0, ""])[1])
        if not me and "open" not in faults and not ("make" in faults and verb == "POST"):
            return self.send(401, {})
        body = None
        if verb in ("POST", "PUT"):
            try:
                body = json.loads(raw)
                if "wrapped" in faults:
                    body = body["note"] if isinstance(body, dict) else None
                    assert body is not None
                if "loose" not in faults:
                    assert isinstance(body, dict) and all(isinstance(body.get(k), str) and 0 < len(body[k]) < 5000 for k in ("title", "text"))
                else:
                    body["title"].upper()
            except (ValueError, AssertionError):
                return self.send(400, {})
            except (TypeError, KeyError, AttributeError):
                return self.send(500, {})
        box = re.fullmatch(r"/box/(\w+)(/notes.*)", self.path)
        if box and (box[1] != me and "open" not in faults):
            return self.send(403, {})
        nested, self.path = bool(box), box[2] if box else self.path
        if self.path == "/notes":
            if verb == "POST":
                self.server.last += 1
                n = notes[self.server.last] = {"id": self.server.last, "owner": me, "title": body["title"], "text": body["text"]}
                if "owner" in faults:
                    n["owner"] = body.get("owner", me)
                if "location" in faults:
                    return self.send(201, {}, to=f"/notes/{n['id']}")
                if "numbers" in faults:  # every box counts from 1
                    n["id"] = sum(x["owner"] == me for x in self.server.all)
                    self.server.all.append(n); n["id"] += 1
                return self.send(201, {"note": {"user": {"id": 7000}, **n}} if "user first" in faults else {"note": n})
            if "pages" in faults:
                return self.send(200, [])
            return self.send(200, [n for n in notes.values() if n["owner"] == me or "list" in faults])
        i = self.path.rsplit("/", 1)[-1]
        if "name" in faults:  # the title is the id
            i = next((str(k) for k, x in notes.items() if x["title"] == unquote(i, errors="surrogatepass")), "none")
        n = notes.get(int(i)) if i.isdigit() else None
        if "numbers" in faults:
            n = next((x for x in notes.values() if x["owner"] == box[1] and str(x["id"]) == i), None)
        if n is None and "upsert" in faults and verb == "PUT" and i.isdigit() and len(i) < 9:
            return self.send(200, {})
        if n is None and "missing" in faults and verb == "PUT":
            return self.send(500, {})
        if n is None or n.get("gone") and "undead" not in faults:
            return self.send(404, {})
        if verb == "DELETE" and "keep" in faults and me == "ann":
            return self.send(403, {})
        if n["owner"] is None and "hidden" in faults:
            return self.send(404, {})
        if n["owner"] != me and "late" in faults and verb == "DELETE":  # says no when it is done
            notes.pop(n["id"])
        if n["owner"] != me and "late put" in faults and verb == "PUT":
            n["text"] = body["text"]
        if n["owner"] != me and not {"GET": "read", "PUT": "write", "DELETE": "drop"}[verb] in faults and "open" not in faults and not (nested and "box" in faults):
            return self.send(200, {}) if "polite" in faults and verb == "DELETE" else self.send(403, {})
        if verb == "GET" and "blind" in faults:
            return self.send(404, {})
        if verb == "GET" and "shy" in faults:
            return self.send(200, {"note": {k: v for k, v in n.items() if k != "owner"}})
        if verb == "GET":
            return self.send(200, {"note": n})
        if verb == "DELETE":
            n["gone"] = True
            if not faults & {"undead", "ghost"}:
                del notes[next(k for k, x in notes.items() if x is n)]
            return self.send(204)
        new = {**n, "title": body["title"], "text": body["text"]}
        if "echo" not in faults:
            n.update(new)
        return self.send(200, {"note": new})

    do_GET = do_POST = do_PUT = do_DELETE = go


class Api(unittest.TestCase):
    PLAN = {"owner": {"Authorization": "Bearer aaaaaaaaaaaaaaaa"}, "other": {"Authorization": "Bearer ${TW_TEST_B}"},
            "records": [{"name": "note", "create": "POST /notes", "body": {"title": "note {n}", "text": "hello"}, "id": "note.id", "read": "GET /notes/{id}",
                         "update": "PUT /notes/{id}", "change": {"text": "changed"}, "delete": "DELETE /notes/{id}", "list": "GET /notes",
                         "locked": {"owner": "bob"}, "pages": ["/view/{id}"]}]}

    def setUp(self):
        os.environ["TW_TEST_B"] = "bbbbbbbbbbbbbbbb"
        self.addCleanup(os.environ.pop, "TW_TEST_B", None)
        quick = mock.patch("api.AGAIN", (0, 0)); quick.start(); self.addCleanup(quick.stop)

    def tw(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = tw.main(["api", *args])
        return code, out.getvalue(), err.getvalue()

    def ask(self, *faults, plan=None, record=None, args=("--json",)):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Notes)
        server.handle_error = lambda *a: None
        server.faults, server.notes, server.last, server.count, server.all = set(faults), {}, 0, 0, []
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.server = server
        plan = {"base": f"http://127.0.0.1:{server.server_port}", **self.PLAN, **(plan or {})}
        if record:
            plan["records"] = [{k: v for k, v in {**self.PLAN["records"][0], **record}.items() if v is not None}]
        try:
            with tempfile.TemporaryDirectory() as d:
                p = Path(d) / "plan.json"; p.write_text(json.dumps(plan), encoding="utf-8")
                return self.tw(str(p), *args)
        finally:
            server.shutdown(); server.server_close()

    def found(self, *faults, **k):
        code, out, err = self.ask(*faults, **k)
        self.assertEqual(err, "")
        d = json.loads(out)
        self.assertEqual(code, 1 if d["bugs"] else 0)
        return {(f["kind"], f["check"]) for f in d["found"]}, d

    def test_a_sound_server_gets_no_word(self):
        found, d = self.found()
        self.assertEqual(found, set(), d["found"])
        self.assertEqual(set(d["checks"]), {"saved", "locked", "stranger", "missing", "bad input", "shown raw", "deleted"})
        self.assertEqual(self.server.notes, {}); self.assertEqual(d["left_behind"], [])

    def test_each_fault_is_found_under_its_name(self):
        for fault, check in {"echo": "saved", "read": "stranger", "write": "stranger", "drop": "stranger", "list": "stranger", "open": "stranger", "unsigned": "stranger",
                             "owner": "locked", "missing": "missing", "undead": "deleted", "loose": "bad input", "crash": "bad input", "raw": "shown raw"}.items():
            with self.subTest(fault):
                found, d = self.found(fault)
                self.assertIn(("BUG", check), found, d["found"])
                if fault not in ("open", "missing", "undead"):
                    self.assertEqual({c for k, c in found if k == "BUG"}, {check}, d["found"])

    def test_who_did_what_is_named(self):
        text = self.ask("drop", args=())[1]
        self.assertIn("other: DELETE /notes/{id} deleted the owner's record (204)", text); self.assertNotIn("other: GET", text); self.assertNotIn("nobody", text)
        text = self.ask("unsigned", args=())[1]
        self.assertIn("spoiled token: GET /notes/{id}", text); self.assertNotIn("nobody:", text)
        self.assertIn("no answer", self.ask("crash", args=())[1])

    def test_the_owners_record_under_a_parent_of_ones_own(self):
        note = self.PLAN["records"][0]
        nested = {**{k: note[k].replace("/notes", "/box/{parent}/notes") for k in ("create", "read", "update", "delete", "list")}, "parent": {"owner": "ann", "other": "bob"}}
        self.assertEqual(self.found(record=nested)[0], set()); self.assertEqual(self.server.notes, {})
        found, d = self.found("box", record=nested)
        self.assertEqual(found, {("BUG", "stranger")}, d["found"]); self.assertEqual(len(d["found"]), 3)
        self.assertTrue(all("under a parent of their own" in f["what"] for f in d["found"]), d["found"])
        self.assertEqual(self.found("box", plan={"records": [{**note, **nested}, note]})[1]["left_behind"], [])

    def test_a_5xx_that_does_not_come_back_is_no_fault_of_the_input(self):
        found, d = self.found("busy")
        self.assertEqual(found, {("LEAD", "server")}, d["found"]); self.assertIn("broke once and not when repeated", d["found"][0]["what"])

    def test_without_a_reading_owner_the_list_tells_what_was_deleted(self):
        self.assertEqual({f["what"] for f in self.found("blind", "drop")[1]["found"] if f["kind"] == "BUG" and f["check"] == "stranger"}, {"other: DELETE /notes/{id} deleted the owner's record (204)"})
        self.assertEqual({(f["kind"], f["check"]) for f in self.found("blind", "polite")[1]["found"]}, {("BUG", "saved"), ("LEAD", "stranger")})

    def test_a_list_that_does_not_show_the_record_is_no_pass(self):
        found, d = self.found("pages")
        self.assertEqual(found, {("NOT CHECKED", "stranger")}, d["found"]); self.assertIn("more pages?", d["found"][0]["what"])
        self.assertEqual(self.found()[1]["checks"]["stranger"] - d["checks"]["stranger"], 3)  # one for each stranger

    def test_a_change_of_the_numbered_text_does_not_blind_the_list(self):
        self.assertIn(("BUG", "stranger"), self.found("list", record={"change": {"title": "changed"}})[0])

    def test_numbers_that_start_again_under_each_parent(self):
        """Bob's note 2 is not Ann's note 2"""
        note = self.PLAN["records"][0]
        nested = {**{k: note[k].replace("/notes", "/box/{parent}/notes") for k in ("create", "read", "update", "delete", "list")}, "parent": {"owner": "ann", "other": "bob"}, "pages": None}
        self.assertEqual(self.found("numbers", record=nested)[0], set())

    def test_ids_in_the_location_header_and_redirects(self):
        for way in ("location", "redirect"):
            found, d = self.found(way, record={"id": "id", "pages": None}); self.assertEqual(found, set(), d["found"])

    def test_a_place_that_shows_more_than_the_record(self):
        """The list knows the owner, the record does not; the list holds other notes too"""
        for faults, want in (((), set()), (("owner",), {("BUG", "locked")})):
            found, d = self.found("shy", *faults, record={"look": "GET /all", "public": ["list"]}); self.assertEqual(found, want, d["found"])

    def test_a_server_that_closes_every_line_is_not_broken(self):
        self.assertEqual(self.found("close")[0], set())

    def test_each_stranger_finds_a_record_to_delete(self):
        what = {f["what"] for f in self.found("open")[1]["found"]}
        for who in ("nobody", "spoiled token"):
            self.assertIn(f"{who}: DELETE /notes/{{id}} deleted the owner's record (204)", what)

    def test_a_put_that_makes_what_is_missing_is_a_lead(self):
        self.assertEqual({(f["kind"], f["check"]) for f in self.found("upsert")[1]["found"]}, {("LEAD", "missing"), ("LEAD", "deleted")})

    def test_a_deleted_record_in_the_list(self):
        found, d = self.found("ghost"); self.assertEqual(found, {("BUG", "deleted")}, d["found"]); self.assertIn("still shows", d["found"][0]["what"])

    def test_a_server_that_dies_on_the_way_is_no_pass(self):
        with mock.patch("api.WAITS", (0,)):
            code, out, _ = self.ask("die", "pages", args=())
        self.assertEqual(code, 2, out); self.assertIn("stopped early: no connection to", out)

    def test_a_token_is_spoiled_where_it_is_read(self):
        jwt = "Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJhIn0.dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
        got = api.Run._spoil(jwt); self.assertEqual(len(got), len(jwt)); self.assertEqual(got[-3:], jwt[-3:]); self.assertNotEqual(got, jwt)

    def test_success_that_did_nothing_is_only_a_lead(self):
        found, d = self.found("polite")
        self.assertEqual(found, {("LEAD", "stranger")}, d["found"])

    def test_a_record_that_moves_with_the_change_is_not_a_refusal(self):
        """Its id is the title, and the change renames it: every later call would ask for a record that is not there."""
        record = {"id": "body.title", "change": {"title": "changed"}, "pages": None}
        self.assertEqual(self.found("name", record=record)[0], {("NOT CHECKED", "saved")})
        d = self.found("name", "read", "write", "drop", record=record)[1]
        self.assertEqual({f["what"].split(" /")[0] for f in d["found"] if f["check"] == "stranger"}, {"other: GET", "other: PUT", "other: DELETE"}, d["found"])

    def test_a_refusal_that_did_it_all_the_same(self):
        for fault, word in {"late": "gone", "late put": "changed"}.items():
            d = self.found(fault)[1]
            self.assertEqual([f["what"].split(" (")[0] for f in d["found"]], [f"other: every call was refused, and the owner's record is {word} all the same"])

    def test_what_the_owner_cannot_delete_says_nothing_about_others(self):
        found, d = self.found("keep")
        self.assertEqual(found, {("NOT CHECKED", "deleted")}, d["found"])
        self.assertEqual(self.found()[1]["checks"]["stranger"] - d["checks"]["stranger"], 3)

    def test_each_stranger_changes_a_value_that_is_not_there_yet(self):
        """After bob's DELETE the record is a new one, with the first values again."""
        whats = [f["what"] for f in self.found("open")[1]["found"] if f["check"] == "stranger"]
        for who in ("other", "nobody", "spoiled token"):
            self.assertIn(f"{who}: PUT /notes/{{id}} changed the owner's record (200)", whats)

    def test_who_may_make_a_record(self):
        d = self.found("make")[1]
        self.assertEqual([f["what"] for f in d["found"]], ["nobody: POST /notes made a record (201)", "spoiled token: POST /notes made a record (201)"])
        self.assertEqual((len(d["left_behind"]), len(self.server.notes)), (2, 2), "nobody can delete the records of nobody, and the report says so")
        self.assertEqual(len(self.found("make", "hidden")[1]["left_behind"]), 2)
        self.assertEqual(self.found("make", record={"public": ["create"]})[0], set())
        nested = {**{k: self.PLAN["records"][0][k].replace("/notes", "/box/{parent}/notes") for k in ("create", "read", "update", "delete", "list")}, "parent": {"owner": "ann", "other": "bob"}}
        self.assertIn("other: POST /box/{parent}/notes made a record under the owner's parent (201)", [f["what"] for f in self.found("open", record=nested)[1]["found"]])

    def test_a_body_in_a_wrapper(self):
        record = {"body": {"note": {"title": "note {n}", "text": "hello"}}, "change": {"note": {"text": "changed"}}}
        found, d = self.found("wrapped", record=record)
        self.assertEqual(found, set(), d["found"]); self.assertEqual(d["checks"], self.found()[1]["checks"])
        self.assertIn(("BUG", "saved"), self.found("wrapped", "echo", record=record)[0])

    def test_every_cookie_is_spoiled(self):
        plan = {w: {"Cookie": f"sess={t}; theme=darkmode"} for w, t in (("owner", "aaaaaaaaaaaa"), ("other", "bbbbbbbbbbbb"))}
        self.assertEqual(self.found("cookie", plan=plan)[0], set())
        self.assertEqual(api.Run._spoil("Basic YW5uOnBhc3M9OTk="), "Basic YW5uOnAhc3M9OTk=")

    def test_the_nearest_id(self):
        self.assertEqual(self.found("user first", record={"id": None})[0], set())
        self.assertEqual(api._nearest({"data": {"user": {"id": 1}, "id": 5}}, "id"), 5)
        self.assertIsNone(api._nearest({"data": [{"id": None}]}, "id"))

    def test_public_calls_are_left_out(self):
        self.assertEqual(self.found("read", "list", record={"public": ["read", "list"]})[0], set())

    def test_a_server_that_counts_requests_is_not_passed(self):
        found, d = self.found("slow down")
        self.assertIn("NOT CHECKED", {k for k, _ in found}); self.assertNotIn("BUG", {k for k, _ in found}, d["found"])
        self.assertTrue(any("counts requests" in f["what"] for f in d["found"])); self.assertLess(d["checks"].get("bad input", 0), 5)

    def test_the_other_user_must_work(self):
        code, _, err = self.ask(plan={"other": {"Authorization": "Bearer expired"}})
        self.assertEqual(code, 2); self.assertIn("every refusal below would mean nothing", err)
        code, _, err = self.ask(plan={"owner": {"Authorization": "Bearer expired"}})
        self.assertEqual(code, 2); self.assertIn("the owner's POST /notes gave 401", err)

    def test_what_the_record_does_not_show_is_no_pass(self):
        found, d = self.found(record={"locked": {"role": "admin"}})
        self.assertEqual(found, {("NOT CHECKED", "locked")}, d["found"])
        found, d = self.found(record={"pages": ["GET /notes/{id}"]})
        self.assertEqual(found, {("NOT CHECKED", "shown raw")}, d["found"])

    def test_a_plan_with_less_in_it(self):
        found, d = self.found(record={k: None for k in ("update", "change", "delete", "list", "locked", "pages")})
        self.assertEqual(found, set(), d["found"])

    def test_refusals(self):
        for change, word in (({"base": "https://api.invalid"}, "not this computer"), ({"other": {}}, "'other' holds"), ({"other": self.PLAN["owner"]}, "the same user"),
                             ({"records": []}, "needs base"), ({"other": {"Authorization": "${TW_NOT_SET}"}}, "no TW_NOT_SET"), ({"base": "http://127.0.0.1:1"}, "no connection to")):
            code, _, err = self.ask(plan=change); self.assertEqual(code, 2); self.assertIn(word, err)
        for change, word in (({"read": "/notes/{id}"}, 'written as "POST /notes"'), ({"read": "GET /notes"}, "no {id}"), ({"change": None}, "go together"), ({"body": {"title": "x", "text": "y"}}, "put {n}"),
                             ({"lokced": {}}, "unknown lokced"), ({"public": ["raed"]}, "public takes"), ({"public": "read"}, "list of texts"), ({"locked": []}, "object of fields"), ({"parent": {"owner": 1, "other": 2}}, "stands as {parent}"), ({"read": "GET /box/{parent}/notes/{id}"}, "stands as {parent}")):
            code, _, err = self.ask(record=change); self.assertEqual(code, 2, word); self.assertIn(word, err)
        self.assertEqual(self.tw()[0], 2); self.assertEqual(self.tw("no-such.json")[0], 2)
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "p.json"; p.write_text("{", encoding="utf-8"); self.assertIn("is no JSON", self.tw(str(p))[2])

    def test_a_timeout_that_is_none(self):
        for t in ("0", "-1", "nan", "inf"):
            code, _, err = self.ask(args=("--timeout", t))
            self.assertEqual(code, 2); self.assertIn("--timeout takes seconds", err)

    def test_the_example_is_a_plan(self):
        code, out, _ = self.tw("--example"); self.assertEqual(code, 0)
        self.assertEqual(self.ask(record={**json.loads(out)["records"][0], "locked": {"owner": "bob"}})[0], 0)


if __name__ == "__main__":
    unittest.main()
