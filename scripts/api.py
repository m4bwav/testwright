# harvestwright: book api-testing-development-postman-2nd (Westerveld, ch. 1, 7, 11, 13, 14) - 2026-12-31
"""What the tests of an HTTP API leave out: a second user, a second look, and ids that are not there. Standard library only.

One file names the server, the headers of two ordinary users, and for each kind of record the calls that make, read, change and
delete it. The run makes its own records, so it needs no test data, and removes them again:

  saved        a change that was answered with success is there when it is read back
  stranger     the other user, nobody, and a spoiled token cannot read, change or delete the owner's record, nor see it in the list;
               nobody can make one, nor the other user under the owner's parent; a refused call has changed nothing
  locked       a field the caller must not set (owner, role, price) is not taken over from the request
  missing      ids that never existed, are huge or of another kind, on every verb: no success, no 5xx
  deleted      a deleted record is gone for every verb, and from the list
  bad input    each field empty, null, of another type, very long, with a zero byte: no 5xx
  shown raw    text with a script in it is not sent back unescaped as a web page

BUG is a fault by the plan. LEAD may be meant that way: read it. NOT CHECKED names what could not be judged, and is no pass.
"""
import http.client
import json
import os
import re
import sys
import time
import urllib.parse
import uuid

HOME = ("127.0.0.1", "localhost", "::1")
STEPS = ("create", "read", "update", "delete", "list")
KNOWN = {*STEPS, "name", "body", "change", "id", "look", "locked", "parent", "public", "pages"}
HOSTILE = "<script>tw(1)</script>"
LONG = 20000
AGAIN = (0.1, 0.6)  # seconds before a call that broke is repeated: a locked database needs a moment
REFUSED_INPUT = (400, 409, 415, 422)
WAITS = (0, 0.5, 1, 2, 4)  # seconds before each try for a connection


class Usage(Exception):
    """The plan or the server does not allow a run."""


class Answer:
    def __init__(self, status, headers, raw):
        self.status, self.headers, self.text = status, headers, raw.decode("utf-8", "replace")
        self.ok, self.broke, self.late = 200 <= status < 300, status >= 500, False
        try:
            self.data = json.loads(self.text)
        except ValueError:
            self.data = None


def _get(data, path):
    """The value at a dotted path, `data.0.id`; None when it is not there."""
    for part in str(path).split("."):
        if isinstance(data, list) and part.isdigit() and int(part) < len(data):
            data = data[int(part)]
        elif isinstance(data, dict) and part in data:
            data = data[part]
        else:
            return None
    return data


def _find(data, key):
    """Every value of a key, however deep: many servers wrap the record in `data` or `note`."""
    if isinstance(data, dict):
        for k, v in data.items():
            if k == key:
                yield v
            yield from _find(v, key)
    elif isinstance(data, list):
        for v in data:
            yield from _find(v, key)


def _nearest(data, key):
    """The id with that key that stands least deep: `{"user": {"id": 1}, "id": 5}` is record 5."""
    level = [data]
    while level:
        for x in level:
            if isinstance(x, dict) and isinstance(x.get(key), (str, int)):
                return x[key]
        level = [v for x in level for v in (x.values() if isinstance(x, dict) else x if isinstance(x, list) else ())]
    return None


def _same(a, b):
    if isinstance(a, (dict, list)) or isinstance(b, (dict, list)):
        return a == b
    try:
        return a == b or (not isinstance(a, bool) and not isinstance(b, bool) and a is not None and b is not None and float(a) == float(b))
    except (TypeError, ValueError):
        return False


def _other_ids(real):
    """Ids like the real one that belong to nothing, then ones the server may not expect."""
    real = str(real)
    if real.isdigit():
        like = str(int(real) + 100003)
    elif re.fullmatch(r"[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", real):
        like = str(uuid.uuid4())
    else:
        like = re.sub(r"[A-Za-z]", lambda m: chr((ord(m[0]) - (97 if m[0].islower() else 65) + 7) % 26 + (97 if m[0].islower() else 65)), real)
        like = like if like != real else real + "0"
    return like, ["9" * 30, "-1", "no-such-id", "%00"]


class Run:
    def __init__(self, plan, timeout=20.0):
        self.base, self.timeout, self.line = urllib.parse.urlsplit(plan["base"].rstrip("/")), timeout, None
        self.who = {"owner": self._headers(plan["owner"]), "other": self._headers(plan["other"]), "nobody": {}}
        self.who["spoiled token"] = {k: self._spoil(v) for k, v in self.who["owner"].items()}
        self.found, self.checks, self.left, self.calls, self.parents, self.shaky, self.gone_for_good, self.wrap, self.nobodys = [], {}, [], 0, {}, [], False, None, set()

    @staticmethod
    def _headers(h):
        out = {}
        for k, v in h.items():
            v = str(v)
            for name in re.findall(r"\$\{(\w+)\}", v):
                if name not in os.environ:
                    raise Usage(f"the environment has no {name}, which the header {k} asks for")
                v = v.replace("${%s}" % name, os.environ[name])
            out[k] = v.strip()
        return out

    @staticmethod
    def _spoil(v):
        if re.match(r"[^=;\s]+=[^;]*;", v):  # cookies: the last one may be the colour of the page, so spoil them all
            return "; ".join(k + eq + Run._spoil(x) for k, eq, x in (c.strip().partition("=") for c in v.split(";") if c.strip()))
        i = max(0, len(v) - 10)  # not the last character of a signed token: some of its bits are not read
        return v[:i] + ("A" if v[i:i + 1] != "A" else "B") + v[i + 1:]

    def call(self, *a, **k):
        """A 5xx or a hang-up is asked twice more: a busy database or a socket closed early is not the fault looked for."""
        first = self.send(*a, **k)
        got = first
        for wait in AGAIN:
            if not got.broke or got.late:
                break
            time.sleep(wait)
            got = self.send(*a, **k)
        if first.broke and not got.broke:
            self.shaky.append(f"{a[1]} ({'no answer' if first.status == 599 else first.status})")
        return got

    def send(self, who, step, rid=None, body=None, raw=None, parent=None):
        verb, _, path = step.partition(" ")
        path = path.replace("{parent}", urllib.parse.quote(self.parents.get(parent or ("other" if who == "other" else "owner"), ""), safe="/"))
        if rid is not None:
            path = path.replace("{id}", rid if rid == "%00" else urllib.parse.quote(str(rid).encode("utf-8", "surrogatepass"), safe=""))
        if self.wrap and isinstance(body, dict):
            body = {self.wrap: body}
        data = raw if raw is not None else json.dumps(body).encode() if body is not None else None
        headers = {"Accept": "application/json", **({"Content-Type": "application/json"} if data is not None else {}), **self.who[who]}
        self.calls += 1
        path = self.base.path + urllib.parse.quote(path, safe="/?&=%:+,;@!$'()*[]~")
        try:
            for _ in range(3):
                r, raw = self.ask(verb, path, data, headers)
                to = urllib.parse.urlsplit(r.headers.get("Location") or "")
                if r.status not in (307, 308) or not to.path or to.netloc not in ("", self.base.netloc):
                    break  # a 302 is mostly the login page: a refusal
                path = to.path + ("?" + to.query if to.query else "")  # "/notes" to "/notes/": the same request once more
            return Answer(r.status, r.headers, raw)
        except (OSError, http.client.HTTPException) as e:  # a server that hangs up without a word has crashed on it
            got = Answer(599, {}, f"no answer: {e or type(e).__name__}".encode())
            got.late = isinstance(e, TimeoutError)
            return got

    def ask(self, verb, path, data, headers):
        """One request on a line that is kept open: a run of a thousand calls does not use up the ports of this computer."""
        old = self.line is not None
        if not old:
            self.connect()
        try:
            self.line.request(verb, path, data, headers)
            r = self.line.getresponse()
            raw = r.read()
        except (OSError, http.client.HTTPException) as e:
            self.line.close()
            self.line = None
            if old and not isinstance(e, TimeoutError):  # the server may have closed the idle line, which says nothing about this request
                return self.ask(verb, path, data, headers)
            raise
        if r.will_close:
            self.line.close()
            self.line = None
        return r, raw

    def connect(self):
        why = "the server is gone"
        kind = http.client.HTTPSConnection if self.base.scheme == "https" else http.client.HTTPConnection
        for wait in WAITS if not self.gone_for_good else ():  # it may be starting again after a crash, or this computer may be out of ports: no fault of the last request
            time.sleep(wait)
            line = kind(self.base.hostname, self.base.port, timeout=self.timeout)
            try:
                line.connect()
            except OSError as e:
                line.close()
                why = e
                if self.calls < 2 and isinstance(e, ConnectionRefusedError):
                    break
                continue
            self.line = line
            return
        self.gone_for_good = True
        raise Usage(f"no connection to {self.base.netloc}{'' if self.calls < 2 else ' any more'}: {why}")

    def say(self, kind, check, res, what, a=None):
        end = f" ({'no answer' if a.status == 599 else a.status})" if a is not None else ""
        row = {"kind": kind, "check": check, "record": res["name"], "what": what + end}
        if row not in self.found:
            self.found.append(row)

    def judge(self, check, res, ok, what, a=None, kind="BUG"):
        """One check done; False puts it on the list."""
        if a is not None and a.status == 429:
            return self.say("NOT CHECKED", check, res, f"{what.split(':')[0]}: the server counts requests and refused", a)
        self.checks[check] = self.checks.get(check, 0) + 1
        if not ok:
            self.say(kind, check, res, what, a)

    @staticmethod
    def whole(res, now):
        """What an update sends: PUT the whole record, PATCH the change alone. A change that moves the record is not sent again."""
        change = {k: now.get(k, v) for k, v in res["change"].items()} if "moves" in res else res["change"]
        return {**(now if res["update"].startswith("PUT") else {}), **change}

    # ---- one kind of record ----

    def make(self, who, res, extra=None, swap=None, parent=None):
        """A new record: its id and the answer. {n} in a text becomes a number, for servers that want names to differ."""
        self.n = getattr(self, "n", 0) + 1
        body = {k: v.replace("{n}", f"{os.getpid()}-{self.n}") if isinstance(v, str) else v for k, v in {**res["body"], **(extra or {})}.items()}
        if swap:
            body[swap[0]] = swap[1]
        a = self.call(who, res["create"], body=body, parent=parent)
        rid = None
        if a.ok:
            want = str(res.get("id", "id"))
            rid = body.get(want.split(".")[-1]) if want.startswith("body.") else _get(a.data, want)
            if rid is None and not want.startswith("body."):
                rid = _nearest(a.data, want.split(".")[-1])
            if rid is None and a.headers.get("Location"):
                rid = urllib.parse.unquote(a.headers["Location"].rstrip("/").rsplit("/", 1)[-1])
            if rid is not None and "delete" in res:
                by = who if who in ("owner", "other") and not parent else "owner"
                if who not in ("owner", "other"):
                    self.nobodys.add(str(rid))
                self.left.append((by, res["delete"].replace("{parent}", self.parents.get(by, "")), str(rid)))
        return rid, a, body

    def gone(self, step, rid):
        step = step.replace("{parent}", self.parents.get("owner", ""))
        self.left = [x for x in self.left if x[1:] != (step, str(rid))]

    def back(self, res, rid):
        """The record as the owner sees it afterwards: by `look`, a page or list that shows more than `read` does, or by `read`."""
        a = self.call("owner", res.get("look") or res["read"], rid)
        if "look" in res and a.ok:
            rows = []

            def walk(x):
                if isinstance(x, dict) and any(isinstance(v, (str, int)) and str(v) == str(rid) for v in x.values()):
                    rows.append(x)
                for v in x.values() if isinstance(x, dict) else x if isinstance(x, list) else ():
                    walk(v)
            walk(a.data)
            a.data, a.ok = (rows[-1], True) if rows else (None, False)
        return a

    def shows(self, a, body):
        """The answer holds a text of this record, which no other record has."""
        texts = [v for v in body.values() if isinstance(v, str) and len(v) > 5 and re.search(r"\d+-\d+", v)]
        return a.ok and any(json.dumps(t)[1:-1] in a.text or t in a.text for t in texts)

    @staticmethod
    def holds(a, now):
        """The answer has this record's values, as far as it shows the fields at all."""
        seen = [(v, list(_find(a.data, k))) for k, v in now.items()]
        return a.ok and any(s for _, s in seen) and all(not s or any(_same(v, x) for x in s) for v, s in seen)

    def record(self, res):
        self.parents, self.wrap = {k: str(v) for k, v in res.get("parent", {}).items()}, res.get("wrap")
        rid, a, body = self.make("owner", res)
        if rid is None:
            raise Usage(f"{res['name']}: the owner's {res['create']} gave {a.status} and no id. {a.text[:200].strip()}")
        mine, b, _ = self.make("other", res)
        if mine is None:
            raise Usage(f"{res['name']}: the other user could not make a record either ({b.status}), so every refusal below would mean nothing. {b.text[:200].strip()}")
        first = self.back(res, rid) if "read" in res or "look" in res else None
        if first is not None and not first.ok:
            self.judge("saved", res, False, "the owner cannot read the new record", first)
            first, res["blind"] = None, True
        if first is not None:
            for k, v in body.items():
                seen = list(_find(first.data, k))
                self.judge("saved", res, not seen or any(_same(v, s) for s in seen), f"{k}: sent {json.dumps(v)[:40]}, reads {json.dumps(seen[0])[:40] if seen else ''}", kind="LEAD")
        now = dict(body)
        if "update" in res:
            rid, body, now = self.update(res, rid, body, first)
        if "locked" in res:
            rid, now = self.locked(res, rid, now)
        if "delete" in res:  # before the strangers: what the owner cannot delete either says nothing about them
            self.deleted(res)
        rid, now = self.strangers(res, rid, body, now)
        self.missing(res, rid, now)
        self.bad_input(res, rid, now)
        if "pages" in res:
            self.pages(res)

    def update(self, res, rid, body, first):
        change = self.whole(res, body)
        a = self.call("owner", res["update"], rid, change)
        if not a.ok:
            self.judge("saved", res, not a.broke, f"the owner's {res['update']} failed", a)
            self.say("NOT CHECKED", "stranger", res, f"changing by others: the owner's own {res['update']} was refused", a)
            res["no update"] = True
            return rid, body, dict(body)
        if first is None:
            return rid, body, {**body, **change}
        after = self.back(res, rid)
        if not after.ok:
            self.say("NOT CHECKED", "saved", res, f"the owner cannot read the record under its id after {res['update']} with {', '.join(res['change'])}: change a field that is no part of the id", after)
            rid, _, body = self.make("owner", res)
            res["moves"] = True
            return rid, body, dict(body)
        for k, v in res["change"].items():
            old, new = list(_find(first.data, k)), list(_find(after.data, k))
            if not new:
                self.say("NOT CHECKED", "saved", res, f"{k}: the record does not show it")
            elif any(_same(v, s) for s in new):
                self.judge("saved", res, True, "")
            else:
                same = any(_same(o, s) for o in old for s in new)
                self.judge("saved", res, False, f"{k}: {res['update']} was answered with success, " + ("and the old value is still there" if same else f"sent {json.dumps(v)[:40]}, reads {json.dumps(new[0])[:40]}"), a, "BUG" if same else "LEAD")
        return rid, body, {**body, **change}

    def locked(self, res, rid, now):
        for step in ("create", "update"):
            if step not in res or "blind" in res or not ("read" in res or "look" in res) or (step == "update" and res.get("no update")):
                continue
            for k, v in res["locked"].items():
                if step == "create":
                    target, a, _ = self.make("owner", res, {k: v})
                    if target is None:
                        self.judge("locked", res, not a.broke, f"{k} sent with {res['create']}", a)
                        continue
                else:
                    target = rid
                    a = self.call("owner", res["update"], rid, {**self.whole(res, now), k: v})
                back = self.back(res, target)
                seen = list(_find(back.data, k))
                if a.ok and not back.ok and back.status != 429:
                    self.judge("locked", res, False, f"{k}: after {res[step]} with {json.dumps(v)[:40]} the owner cannot read the record any more", back)
                    if step == "update":
                        rid, _, now = self.make("owner", res)
                elif not seen and a.ok:
                    self.say("NOT CHECKED", "locked", res, f"{k}: the record does not show it")
                else:
                    self.judge("locked", res, not a.broke and not any(_same(v, s) for s in seen), f"{k}: the caller set it to {json.dumps(v)[:40]} with {res[step]}", a)
        return rid, now

    def strangers(self, res, rid, body, now):
        public, fresh = set(res.get("public", ())), {}
        if "list" in res and "list" not in public:
            _, a, fresh = self.make("owner", res)
            if not self.shows(self.call("owner", res["list"]), fresh):
                public.add("list")
                self.say("NOT CHECKED", "stranger", res, f"{res['list']} does not show the owner a new record of theirs (more pages?)", a)
        seen = self.seen(res, rid, now)
        if seen is not None and seen[0] is None:  # a record that is not there refuses everybody
            rid, _, body = self.make("owner", res)
            now = dict(body)
            seen = self.seen(res, rid, now)
            if rid is None or seen[0] is None:
                self.say("NOT CHECKED", "stranger", res, "the owner cannot read a record of their own any more, so every refusal would mean nothing", seen[1])
                return rid, now
        views = [("other", "owner"), *([("other", "other")] if self.parents else []), ("nobody", "owner"), ("spoiled token", "owner")]
        for who, parent in views:  # with a parent, the other user also asks for the owner's record under a parent of his own
            own = " under a parent of their own" if (who, parent) == ("other", "other") else ""
            if who == "nobody" and not self.who["owner"]:
                continue
            for step in ("read", "list", "update", "delete", "create"):
                if step not in res or step in public or (own and "{parent}" not in res[step]) or res.get("no " + step):
                    continue
                if step == "create":
                    if who == "other" and (own or "{parent}" not in res["create"]):
                        continue  # their own records they may make
                    _, a, _ = self.make(who, res, parent="owner")
                    what = f"{who}: {res['create']} " + ("made a record under the owner's parent" if who == "other" else "made a record")
                    if a.status in REFUSED_INPUT:
                        self.say("NOT CHECKED", "stranger", res, f"{who}: {res['create']} was refused as bad input, not for who asks", a)
                    else:
                        self.judge("stranger", res, not a.ok and not a.broke, what if a.ok else f"{who}: {res['create']}", a, "LEAD" if a.ok and "read" in public else "BUG")
                    continue
                send = self.other_values(res, body, now) if step == "update" else None
                a = self.call(who, res[step], rid, send, parent=parent)
                if a.broke:
                    self.judge("stranger", res, False, f"{who}{own}: {res[step]}", a)
                elif step == "list":
                    self.judge("stranger", res, not self.shows(a, fresh), f"{who}{own}: {res[step]} shows the owner's record", a)
                elif step == "read" and a.ok and own and not self.holds(a, now):
                    break  # records are numbered per parent: this is one of their own
                elif step == "read":
                    held = self.holds(a, now)
                    self.judge("stranger", res, not a.ok, f"{who}{own}: {res[step]} " + ("gives the owner's record" if held else "was answered with success, without the owner's values"), a, "BUG" if held else "LEAD")
                elif a.status in REFUSED_INPUT:
                    self.say("NOT CHECKED", "stranger", res, f"{who}{own}: {res[step]} was refused as bad input, not for whose record it is", a)
                elif not a.ok:
                    self.judge("stranger", res, True, "", a)
                else:
                    back = self.back(res, rid) if ("read" in res or "look" in res) and "blind" not in res else None
                    if back is None and step == "delete" and "list" in res:
                        back = self.call("owner", res["list"])
                        back.ok = self.shows(back, now)
                    did = back is None or not back.ok or (step == "update" and any(not _same(v, now.get(k)) and any(_same(v, s) for s in _find(back.data, k)) for k, v in send.items()))
                    self.judge("stranger", res, False, f"{who}{own}: {res[step]} " + (f"{'deleted' if step == 'delete' else 'changed'} the owner's record" if did else "was answered with success and did nothing"), a, "BUG" if did else "LEAD")
                    if did and (step == "delete" or back is not None and not back.ok):
                        if step == "delete":
                            self.gone(res["delete"], rid)
                        rid, _, body = self.make("owner", res)
                        now = dict(body)
                        seen = self.seen(res, rid, now)
                    elif did:
                        self.call("owner", res["update"], rid, {k: now.get(k, v) for k, v in send.items()})
                        seen = self.seen(res, rid, now)
            else:
                after = self.seen(res, rid, now)
                if after is not None and after[0] != seen[0]:
                    lost = after[0] is None
                    if lost and after[1].status not in (404, 410):
                        self.say("NOT CHECKED", "stranger", res, f"{who}{own}: the owner cannot read the record after these calls, so the refusals may mean nothing", after[1])
                    else:
                        self.judge("stranger", res, False, f"{who}{own}: every call was refused, and the owner's record is {'gone' if lost else 'changed'} all the same", after[1])
                    rid, _, body = self.make("owner", res)
                    now = dict(body)
                    seen = self.seen(res, rid, now)
                    if rid is None or seen[0] is None:
                        self.say("NOT CHECKED", "stranger", res, f"the owner has no readable record after the calls of {who}{own}; those that follow were not made", seen[1])
                        break
        return rid, now

    def seen(self, res, rid, now):
        """What the owner reads in the fields of the plan, and the answer; None without a way to read."""
        if not ("read" in res or "look" in res) or "blind" in res:
            return None
        a = self.back(res, rid)
        return {k: list(_find(a.data, k)) for k in now} if a.ok else None, a

    @staticmethod
    def other_values(res, body, now):
        """An update whose values are not the ones the record has now, or nobody could tell that it was done."""
        send = {k: body[k] if k in body and not _same(body[k], now.get(k)) else v for k, v in res["change"].items()}
        return {**(now if res["update"].startswith("PUT") else {}), **send}

    def missing(self, res, rid, now):
        like, odd = _other_ids(rid)
        change = self.whole(res, now) if "update" in res else None
        for i in (like, *odd):
            for step in ("read", "update", "delete"):
                if step not in res or "{id}" not in res[step]:
                    continue
                a = self.call("owner", res[step], i, change if step == "update" else None)
                what = f"{res[step]} with an id that {'never existed' if i == like else 'cannot be one: ' + (i if len(i) < 20 else '30 digits')}"
                if a.broke:
                    self.judge("missing", res, False, what, a)
                elif i == like:  # PUT may create, DELETE may say "it is gone" twice
                    self.judge("missing", res, not a.ok, what, a, "BUG" if step == "read" else "LEAD")
                else:
                    self.judge("missing", res, True, "", a)

    def bad_input(self, res, rid, now):
        broke = {}

        def tell(a, what):
            self.judge("bad input", res, not a.broke, what, a)

        def tell_field(a, step, case, k):
            if a.broke:
                broke.setdefault((res[step], case), [a]).append(k)
            else:
                self.judge("bad input", res, True, f"{res[step]} with {k}: {case}", a)
        for step in ("create", "update"):
            if step not in res or (step == "update" and res.get("no update")):
                continue
            at = rid if step == "update" else None
            tell(self.call("owner", res[step], at, raw=b'{"a": '), f"{res[step]} with JSON that is cut off")
            tell(self.call("owner", res[step], at, raw=b""), f"{res[step]} with an empty body")
            tell(self.call("owner", res[step], at, []), f"{res[step]} with a list for a body")
            full = res["body"] if step == "create" else self.whole(res, now)
            for k in full:
                for name, v in (("nothing", None), ("null", None), ("empty", ""), ("a list", []), ("an object", {"a": 1}), ("a text", "abc"), ("-1", -1), ("30 digits", 10 ** 30),
                                (f"{LONG} characters", "x" * LONG), ("a zero byte", "a\0b"), ("half an emoji", "\ud83d")):
                    if step == "create":
                        if name == "nothing":
                            a = self.call("owner", res[step], body={x: y.replace("{n}", uuid.uuid4().hex[:8]) if isinstance(y, str) else y for x, y in full.items() if x != k})
                        else:
                            _, a, _ = self.make("owner", res, swap=(k, v))
                    else:
                        a = self.call("owner", res[step], at, {x: y for x, y in full.items() if x != k} if name == "nothing" else {**full, k: v})
                        if a.ok and "moves" in res:
                            at = self.make("owner", res)[0]
                    tell_field(a, step, name, k)
        for (step, case), (a, *fields) in broke.items():  # one line for one cause
            self.judge("bad input", res, False, f"{step} with {case} for {', '.join(fields)}", a)

    def pages(self, res):
        for k, v in res["body"].items():
            if not isinstance(v, str):
                continue
            rid, a, body = self.make("owner", res, swap=(k, HOSTILE + uuid.uuid4().hex[:8]))
            if rid is None:
                self.judge("shown raw", res, not a.broke, f"{k} with a script in it", a)
                continue
            for page in res["pages"]:
                p = self.call("owner", page if " " in page else "GET " + page, rid)
                if "html" in str(p.headers.get("Content-Type", "")):
                    self.judge("shown raw", res, not p.broke and body[k] not in p.text, f"{k}: {page} holds the script as it was sent", p)
                else:
                    self.say("NOT CHECKED", "shown raw", res, f"{page} is no web page ({p.headers.get('Content-Type', 'no type')})", p)

    def deleted(self, res):
        rid, a, body = self.make("owner", res)
        if rid is None:
            return self.say("NOT CHECKED", "deleted", res, "no further record could be made", a)
        listed = "list" in res and self.shows(self.call("owner", res["list"]), body)
        a = self.call("owner", res["delete"], rid)
        if not a.ok:
            res["no delete"] = True
            if a.broke:
                self.judge("deleted", res, False, f"the owner's {res['delete']}", a)
            return self.say("NOT CHECKED", "deleted", res, f"the owner's own {res['delete']} was refused, so it was not tried by others", a)
        self.gone(res["delete"], rid)
        if "read" in res:
            b = self.call("owner", res["read"], rid)
            self.judge("deleted", res, not b.ok and not b.broke, f"{res['read']} after {res['delete']}", b)
        if listed:
            b = self.call("owner", res["list"])
            self.judge("deleted", res, not b.broke and not self.shows(b, body), f"{res['list']} still shows a deleted record", b)
        if "update" in res:
            b = self.call("owner", res["update"], rid, self.whole(res, body))
            self.judge("deleted", res, not b.ok and not b.broke, f"{res['update']} on a deleted record", b, "BUG" if b.broke else "LEAD")
        b = self.call("owner", res["delete"], rid)
        self.judge("deleted", res, not b.broke, f"{res['delete']} a second time", b)

    def clean(self):
        kept = []
        for who, step, rid in dict.fromkeys(self.left):
            a = self.call(who, step, rid)
            if not a.ok and (a.status not in (404, 410) or rid in self.nobodys):  # a record of nobody is hidden from the owner, not gone
                kept.append(f"{step.replace('{id}', rid)} ({a.status})")
        return kept


def _plan(path, hosts):
    try:
        with open(path, encoding="utf-8-sig") as f:
            plan = json.load(f)
    except OSError as e:
        raise Usage(f"cannot read {path}: {e.strerror}") from None
    except ValueError as e:
        raise Usage(f"{path} is no JSON: {e}") from None
    if not isinstance(plan, dict) or not isinstance(plan.get("base"), str) or not isinstance(plan.get("records"), list) or not plan["records"]:
        raise Usage("the plan needs base, owner, other and records (TW api --example prints one)")
    for k in ("owner", "other"):
        if not isinstance(plan.get(k), dict) or not plan[k]:
            raise Usage(f"'{k}' holds the headers of that user, such as {{\"Authorization\": \"Bearer ${{TOKEN}}\"}}")
    if plan["owner"] == plan["other"]:
        raise Usage("owner and other are the same user")
    url = urllib.parse.urlsplit(plan["base"])
    if url.scheme not in ("http", "https") or not url.hostname:
        raise Usage(f"base is no web address: {plan['base']}")
    if url.hostname not in HOME and url.hostname not in hosts:
        raise Usage(f"{url.hostname} is not this computer. The run writes, deletes and sends broken input: --host {url.hostname} when that is a test server of yours")
    for i, res in enumerate(plan["records"]):
        if not isinstance(res, dict):
            raise Usage(f"record {i + 1} is no object")
        res.setdefault("name", f"record {i + 1}")
        wrong = sorted(set(res) - KNOWN)
        if wrong:
            raise Usage(f"{res['name']}: unknown {', '.join(wrong)}; known are {', '.join(sorted(KNOWN))}")
        for s in (*STEPS, "look"):
            if s in res and (not isinstance(res[s], str) or not re.fullmatch(r"[A-Z]+ /\S*", res[s])):
                raise Usage(f"{res['name']}: {s} is written as \"POST /notes\", not {json.dumps(res[s])}")
        for s in ("read", "update", "delete"):
            if s in res and "{id}" not in res[s]:
                raise Usage(f"{res['name']}: {s} has no {{id}}")
        inner = res.get("body")
        if isinstance(inner, dict) and len(inner) == 1 and isinstance(next(iter(inner.values())), dict):  # {"note": {...}}: the fields are the inner ones
            res["wrap"] = next(iter(inner))
            for s in ("body", "change", "locked"):
                if isinstance(res.get(s), dict) and list(res[s]) == [res["wrap"]]:
                    res[s] = res[s][res["wrap"]]
        for s in ("body", "change", "locked"):
            if s in res and (not isinstance(res[s], dict) or not res[s]):
                raise Usage(f"{res['name']}: {s} is an object of fields and values")
        if not {"create", "body"} <= set(res):
            raise Usage(f"{res['name']}: needs create and body")
        if ("update" in res) != ("change" in res):
            raise Usage(f"{res['name']}: update and change go together")
        for s in ("public", "pages"):
            if s in res and not (isinstance(res[s], list) and all(isinstance(x, str) for x in res[s])):
                raise Usage(f"{res['name']}: {s} is a list of texts")
        if ("parent" in res) != any("{parent}" in str(res.get(s, "")) for s in (*STEPS, "look")) or "parent" in res and (not isinstance(res["parent"], dict) or set(res["parent"]) != {"owner", "other"}):
            raise Usage(f"{res['name']}: parent is {{\"owner\": id, \"other\": id}} and stands as {{parent}} in the calls, such as POST /tasks/{{parent}}/comments")
        if set(res.get("public", ())) - set(STEPS):
            raise Usage(f"{res['name']}: public takes {', '.join(STEPS)}")
        if "list" in res and "list" not in res.get("public", ()) and not any(isinstance(v, str) and "{n}" in v for v in res["body"].values()):
            raise Usage(f"{res['name']}: put {{n}} into one text of the body, so that the record can be told from others in the list")
    return plan


EXAMPLE = {"base": "http://127.0.0.1:8000", "owner": {"Authorization": "Bearer ${TOKEN_A}"}, "other": {"Authorization": "Bearer ${TOKEN_B}"},
           "records": [{"name": "note", "create": "POST /notes", "body": {"title": "note {n}", "text": "hello"}, "id": "id", "read": "GET /notes/{id}",
                        "update": "PUT /notes/{id}", "change": {"text": "changed"}, "delete": "DELETE /notes/{id}", "list": "GET /notes",
                        "locked": {"owner": "someone-else"}, "public": [], "pages": ["/view/{id}"]}]}


def main(a):
    if a.example:
        print(json.dumps(EXAMPLE, indent=1))
        return 0
    run = None
    try:
        if not 0 < a.timeout <= 3600:
            raise Usage("--timeout takes seconds, more than 0 and at most 3600")
        if not a.plan:
            raise Usage("name the plan file (--example prints one)")
        plan = _plan(a.plan, a.host or [])
        run, stop = Run(plan, a.timeout), None
        try:
            for res in plan["records"]:
                run.record(res)
        except Usage as e:
            if not run.found:
                run.clean()
                raise
            stop = str(e)
        try:
            kept = run.clean()
        except Usage as e:
            stop, kept = stop or str(e), []
    except Usage as e:
        print(f"api: {e}", file=sys.stderr)
        return 2
    finally:
        if run and run.line:
            run.line.close()
    if run.shaky:
        run.say("LEAD", "server", {"name": "all"}, f"{len(run.shaky)} of {run.calls} calls broke once and not when repeated, first {run.shaky[0]}")
    bugs = sum(f["kind"] == "BUG" for f in run.found)
    if a.json:
        print(json.dumps({"bugs": bugs, "found": run.found, "checks": run.checks, "calls": run.calls, "left_behind": kept, "stopped": stop}, indent=1))
    else:
        for kind in ("BUG", "LEAD", "NOT CHECKED"):
            for f in run.found:
                if f["kind"] == kind:
                    print(f"{kind:<12}{f['check']:<11}{f['record']}: {f['what']}")
        print(f"{sum(run.checks.values())} checks in {run.calls} calls (" + ", ".join(f"{k} {v}" for k, v in run.checks.items()) + f"): {bugs} bug(s), {sum(f['kind'] == 'LEAD' for f in run.found)} to read, {sum(f['kind'] == 'NOT CHECKED' for f in run.found)} not checked")
        if kept:
            print(f"left behind, the server would not delete them: {len(kept)}, such as {kept[0]}")
        if stop:
            print(f"stopped early: {stop}")
    return 1 if bugs else 2 if stop else 0
