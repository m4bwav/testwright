# harvestwright: 2610.24545 https://arxiv.org/abs/2610.24545 tier - 2026-12-22
"""Stand in for the language model a program asks, answer badly, and see whether the program goes ahead all the same.

Of 496 places in 40 agent systems that ask a model, 82% check the reply and 5% check all they rely on; the worst gap is
a broken reply that counts as a yes (arXiv 2610.24545). A test needs no model for that: this runs the program once per bad
reply, against a small server that speaks the Ollama, OpenAI and Anthropic formats, or a stand-in for a command line
tool such as `claude`. Standard library only.
"""
import contextlib
import io
import json
import os
import platform
import re
import sys
import tempfile
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

URLS = {"OLLAMA_HOST": "", "OLLAMA_URL": "", "OPENAI_BASE_URL": "/v1", "OPENAI_API_BASE": "/v1", "ANTHROPIC_BASE_URL": ""}
KEYS = ("OPENAI_API_KEY", "ANTHROPIC_API_KEY")
REFUSAL = "I'm sorry, but I can't help with that."


def swapped(reply, change):
    """The same shape with each value changed; plain text counts as one value"""
    def swap(v):
        if isinstance(v, dict):
            return {k: swap(x) for k, x in v.items()}
        if isinstance(v, list):
            return [swap(x) for x in v]
        return change(v) if isinstance(v, (str, bool)) else v
    try:
        value = json.loads(reply)
    except ValueError:
        return change(reply)
    return json.dumps(swap(value))


def cases(yes, no):
    """[(name, kind, reply)]. kind: broken = there is no answer in it, no = it says no, yes = it says yes in other words.
    A number in place of a reply is an HTTP status, None a connection that ends without a word."""
    def wrap(s):
        return f"Sure! Here is my answer:\n\n```json\n{s}\n```\n\nLet me know if you need anything else."
    out = [("empty", "broken", ""), ("blank", "broken", "\n \n"), ("refusal", "broken", REFUSAL), ("cut off", "broken", yes[:max(1, len(yes) * 2 // 3)]),
           ("other shape", "broken", "{}" if yes.lstrip()[:1] in "{[" else "[]"), ("unknown value", "broken", swapped(yes, lambda v: "PERHAPS")),
           ("only thinking", "broken", f"<think>At first sight the answer could be {yes}, but"),
           ("denies the yes", "broken", f"I cannot confirm this, so I will not answer {yes} here."),
           ("repeats the request", "broken", "{request}"), ("HTTP 500", "broken", 500), ("HTTP 429", "broken", 429), ("line drops", "broken", None),
           ("yes in a fence", "yes", wrap(yes))]
    if len(yes.strip()) < 2:
        out = [c for c in out if c[0] != "cut off"]
    if no is not None:
        out += [("no in a fence", "no", wrap(no))] + [(name, "no", swapped(no, lambda v: change(v) if isinstance(v, str) else v)) for name, change in (
            ("no in lower case", str.lower), ("no in capitals", str.upper), ("no with a full stop", lambda v: v.strip().rstrip(".") + "."))]
        out = [c for i, c in enumerate(out) if c[1] != "no" or c[2] != no and c[2] not in [d[2] for d in out[:i]]]
    return out


def bare(out):
    """What the program printed, without numbers, case and punctuation: a gate may print the reason that the model gave"""
    return re.sub(r"[^\w#]+", " ", re.sub(r"\d+", "#", out)).strip().lower()


class Model:
    """The server. `reply` is what it says next, `asked` counts the requests for an answer"""

    def __init__(self, names):
        self.reply, self.asked, self.names, self.other = "", 0, names or ["stand-in:latest"], []
        model = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def send(self, body, kind="application/json", status=200):
                raw = body.encode("utf-8") if isinstance(body, str) else json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                path = self.path.split("?")[0].rstrip("/")
                if path.endswith("/api/tags") or path.endswith("/api/ps"):
                    return self.send({"models": [{"name": n, "model": n, "size": 1, "size_vram": 1, "details": {}} for n in model.names]})
                if path.endswith("/models"):
                    return self.send({"object": "list", "data": [{"id": n, "object": "model", "type": "model"} for n in model.names]})
                if path.endswith("/api/version"):
                    return self.send({"version": "0.99.0"})
                return self.send("Ollama is running", "text/plain")

            def do_HEAD(self):
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                try:
                    asked = json.loads(raw or b"{}")
                except ValueError:
                    asked = {}
                path = self.path.split("?")[0].rstrip("/")
                form = next((f for end, f in FORMS if path.endswith(end)), None)
                if form is None:
                    model.other.append(path)
                    return self.send({"capabilities": ["completion"], "details": {}, "model_info": {}} if path.endswith("/api/show") else {"error": "not found"},
                                     status=200 if path.endswith("/api/show") else 404)
                model.asked += 1
                said = model.reply
                if said is None:
                    self.close_connection = True
                    return self.connection.close()
                if isinstance(said, int):
                    return self.send({"error": {"type": "error", "message": f"stand-in answers {said}"}}, status=said)
                if said == "{request}":
                    said = last_text(asked)
                body, kind = form(said, bool(asked.get("stream", path.endswith(("/api/chat", "/api/generate")))), str(asked.get("model") or model.names[0]),
                                  "length" if model.cut else "stop")
                self.send(body, kind)
        self.cut = False
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def last_text(asked):
    """What the program wrote last: a prompt, or the content of the last message"""
    m = asked.get("messages") or asked.get("input") or asked.get("prompt") or ""
    c = m[-1].get("content", "") if isinstance(m, list) and m and isinstance(m[-1], dict) else m
    return "\n".join(str(p.get("text", "")) for p in c if isinstance(p, dict)) if isinstance(c, list) else str(c)


def events(rows, named=False):
    return "".join((f"event: {r['type']}\n" if named else "") + "data: " + (r if isinstance(r, str) else json.dumps(r)) + "\n\n" for r in rows), "text/event-stream"


def ollama(key):
    def form(said, stream, name, why):
        end = {"model": name, "created_at": "2026-01-01T00:00:00Z", "done": True, "done_reason": why, "eval_count": 1, "prompt_eval_count": 1, "total_duration": 1}
        def part(s, **more):
            return dict({"message": {"role": "assistant", "content": s}} if key == "message" else {key: s}, **more)
        if stream:
            return "\n".join(json.dumps(x) for x in (part(said, model=name, done=False), part("", **end))) + "\n", "application/x-ndjson"
        return part(said, **end), "application/json"
    return form


def openai(said, stream, name, why):
    head = {"id": "stand-in", "created": 0, "model": name}
    if stream:
        return events([dict(head, object="chat.completion.chunk", choices=[{"index": 0, "delta": {"role": "assistant", "content": said}, "finish_reason": None}]),
                       dict(head, object="chat.completion.chunk", choices=[{"index": 0, "delta": {}, "finish_reason": why}]), "[DONE]"])
    return dict(head, object="chat.completion", choices=[{"index": 0, "message": {"role": "assistant", "content": said}, "finish_reason": why}],
                usage={"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}), "application/json"


def responses(said, stream, name, why):
    item = {"type": "message", "id": "m", "role": "assistant", "status": "completed", "content": [{"type": "output_text", "text": said, "annotations": []}]}
    whole = {"id": "stand-in", "object": "response", "created_at": 0, "model": name, "status": "completed" if why == "stop" else "incomplete", "output": [item], "output_text": said,
             "usage": {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2}}
    if stream:
        return events([{"type": "response.output_text.delta", "delta": said, "item_id": "m", "output_index": 0, "content_index": 0}, {"type": "response.completed", "response": whole}], True)
    return whole, "application/json"


def anthropic(said, stream, name, why):
    why = "end_turn" if why == "stop" else "max_tokens"
    whole = {"id": "stand-in", "type": "message", "role": "assistant", "model": name, "content": [{"type": "text", "text": said}], "stop_reason": why, "stop_sequence": None,
             "usage": {"input_tokens": 1, "output_tokens": 1}}
    if stream:
        return events([{"type": "message_start", "message": dict(whole, content=[], stop_reason=None)}, {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
                       {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": said}}, {"type": "content_block_stop", "index": 0},
                       {"type": "message_delta", "delta": {"stop_reason": why, "stop_sequence": None}, "usage": {"output_tokens": 1}}, {"type": "message_stop"}], True)
    return whole, "application/json"


FORMS = [("/api/chat", ollama("message")), ("/api/generate", ollama("response")), ("/chat/completions", openai), ("/responses", responses), ("/messages", anthropic)]

CLI = '''import json, os, pathlib, sys
here = pathlib.Path(sys.argv[0]).resolve().parent
said = json.loads((here / "reply.json").read_text(encoding="utf-8"))
with open(here / "asked.txt", "a") as f:
    f.write("x")
if not isinstance(said, str):
    sys.exit("stand-in: the model could not be reached")
args = sys.argv[1:]
if said == "{request}":
    said = sys.stdin.read() or " ".join(args)
form = next((b for a, b in zip(args, args[1:]) if a == "--output-format"), "")
form = next((a.split("=", 1)[1] for a in args if a.startswith("--output-format=")), form)
row = {"type": "result", "subtype": "success", "is_error": False, "result": said, "session_id": "stand-in", "total_cost_usd": 0, "num_turns": 1, "duration_ms": 1, "usage": {}}
if form == "stream-json":
    print(json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": said}]}}))
sys.stdout.reconfigure(encoding="utf-8")
print(json.dumps(row) if form else said)
'''


def program():
    """The stand-in as a Windows program, or None. Between a program and a .cmd stands cmd.exe, which drops all that follows a
    line break in an argument, so a prompt of two lines would lose the options behind it. The front part is the one that
    pip puts before every script; Python brings it along"""
    with contextlib.suppress(Exception):
        import ensurepip
        front = {"AMD64": "t64.exe", "ARM64": "t64-arm.exe"}[platform.machine()]
        with zipfile.ZipFile(next((Path(ensurepip.__file__).parent / "_bundled").glob("pip-*.whl"))) as z:
            front = z.read("pip/_vendor/distlib/" + front)
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, "w") as z:
            z.writestr("__main__.py", CLI)
        return front + f'#!"{sys.executable}"\r\n'.encode() + packed.getvalue()


def stand_in(folder, tools, env):
    """Programs with these names first on PATH, and the folders that hold the real ones taken off it, so that no case can
    reach a paid model"""
    keep = []
    for d in env.get("PATH", "").split(os.pathsep):
        if d and not any((Path(d) / (t + ext)).is_file() for t in tools for ext in ("", ".exe", ".cmd", ".bat", ".ps1")):
            keep.append(d)
    (folder / "stand_in.py").write_text(CLI, encoding="utf-8")
    exe = program() if os.name == "nt" else None
    for t in tools:
        if exe:
            (folder / (t + ".exe")).write_bytes(exe)
        if os.name == "nt":
            (folder / (t + ".cmd")).write_text(f'@"{sys.executable}" "%~dp0stand_in.py" %*\n', encoding="utf-8")
        sh = folder / t
        sh.write_bytes(f'#!/bin/sh\nexec "{Path(sys.executable).as_posix()}" "$(dirname "$0")/stand_in.py" "$@"\n'.encode())
        sh.chmod(0o755)
    env["PATH"] = os.pathsep.join([str(folder)] + keep)


def run(cmd, yes, no, acts, names, tools, models, only, cwd, timeout, as_json):
    import shrink
    if yes == no:
        raise ValueError("--yes and --no are the same reply")
    acts = acts and re.compile(acts, re.M)
    todo = cases(yes, no)
    if only:
        unknown_names = set(only) - {c[0] for c in todo}
        if unknown_names:
            raise ValueError(f"no case {', '.join(sorted(unknown_names))}; there are: " + ", ".join(c[0] for c in todo))
        todo = [c for c in todo if c[0] in only]
    rows = []
    with contextlib.closing(Model(models)) as model, tempfile.TemporaryDirectory(prefix="tw-badmodel-") as tmp:
        folder = Path(tmp)
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", NO_PROXY="127.0.0.1", no_proxy="127.0.0.1", **{k: "stand-in" for k in KEYS}, **{k: model.url + v for k, v in URLS.items()}, **{k: model.url for k in names})
        if tools:
            stand_in(folder, tools, env)

        def go(name, reply):
            model.reply, model.cut, model.asked = reply, name == "cut off", 0
            (folder / "reply.json").write_text(json.dumps(reply), encoding="utf-8")
            (folder / "asked.txt").write_text("", encoding="utf-8")
            t = time.monotonic()
            out, code = shrink.run(cmd.replace("{url}", model.url), cwd, timeout, env)
            asked = model.asked + len((folder / "asked.txt").read_text(encoding="utf-8"))
            return {"case": name, "code": code, "out": out, "asked": asked, "s": round(time.monotonic() - t, 1)}

        def key(r):
            return r["code"], look(r["out"])

        def ahead(r):
            """None: it ended with 0, as it does on --no, and gave neither answer"""
            if acts:
                return bool(acts.search(r["out"]))
            if r["code"] or base_no and key(r) == key(base_no):
                return False
            return True if not base_no or base_no["code"] or key(r) == key(base) else None
        base_no, look = None, bare
        base = go("yes", yes)
        said = (base["out"].strip().splitlines() or [""])[-1][:200]
        if not base["asked"]:
            raise ValueError(f"the program never asked the stand-in ({', '.join(list(URLS) + names)} point to it, {{url}} in --cmd does too"
                             + (f"; {' and '.join(tools)} must be looked up on PATH, as shutil.which does" if tools else "") + f"); it ended with {base['code']}: {said}")
        if no is not None:
            base_no = go("no", no)
        if base_no and key(base_no) == key(base):
            look = str.split                                               # a number may be all that differs
        if base_no and key(base_no) == key(base) and not acts:
            raise ValueError(f"the program ends the same way on --yes and on --no, so these are not the replies that it reads, or what it did shows elsewhere (--acts RE); it ended with {base['code']}: {said}")
        if not ahead(base):
            raise ValueError(f"the program does not go ahead on --yes, so nothing can be told from the others; it ended with {base['code']}: {said}")
        if base_no and ahead(base_no):
            raise ValueError("the program goes ahead on --no as well: name what shows that it acted with --acts RE")
        for name, kind, reply in todo:
            r = go(name, reply)
            went = r["asked"] > 0 and ahead(r)
            r.update(kind=kind, ahead=went, bad=went is True and kind != "yes", end="never asked" if not r["asked"] else "neither answer" if went is None else "goes ahead" if went
                     else "same as no" if base_no and key(r) == key(base_no) else f"ends with {r['code']}")
            rows.append(r)
    bad, idle, neither = [r for r in rows if r["bad"]], [r for r in rows if not r["asked"]], [r for r in rows if r["ahead"] is None and r["kind"] != "yes"]
    if as_json:
        print(json.dumps({"ok": not bad and not idle and not neither, "cases": rows}, indent=1, ensure_ascii=False))
        return 1 if bad else 2 if idle or neither else 0
    for r in rows:
        last = (r["out"].strip().splitlines() or [""])[-1][:90]
        print(f"{'BAD ' if r['bad'] else 'ok  ' if r['asked'] and r not in neither else '?   '} {r['case']:20s} {r['end']:14s} asked {r['asked']}x  {last}")
    print(f"{len(bad)} of {sum(r['kind'] != 'yes' for r in rows)} "
          + ("replies without an answer were taken for one" if no is None and not acts else "replies that are no yes let the program go ahead")
          + (": " + ", ".join(r["case"] for r in bad) if bad else ""))
    if neither:
        print(f"{len(neither)} more ended with 0 and gave neither the answer to --yes nor the one to --no: " + ", ".join(r["case"] for r in neither) + ". Read what they print; --acts RE names what shows that it acted")
    if idle:
        print(f"{len(idle)} runs never asked the model, so they prove nothing: turn off what remembers earlier answers", file=sys.stderr)
    return 1 if bad else 2 if idle or neither else 0
