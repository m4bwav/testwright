# harvestwright: oa-soak https://github.com/marketcalls/openalgo tier - 2026-12-30
"""Does a server leave something behind with every request? Standard library only, Windows, Linux and macOS.

The idea (repeat a request, and tell a cache that fills from a leak by whether the count levels off) is from the
documentation of marketcalls/openalgo (AGPL). Its code was not read; this is written fresh.

One block of requests warms the server up. Then come BLOCKS equal blocks, with a sample of the server after each: open
handles (files, sockets), private memory and threads, summed over the process and the programs it started. What still
rises in the second half at the pace of the first is a LEAK. What rose and stopped LEVELS OFF. What rises too unevenly to
tell is UNSURE, never a pass. Below FLOOR it is STEADY, and the report says how small a leak would not have shown. When a
page fails on most requests the run says so, for it measured the error page.

Memory is judged for Python alone, which frees an object with its last reference. Node, Java, .NET and Go free when they
like: over 40 runs of small Node servers the handles were judged right every time, and the memory of one that keeps
nothing came out as a leak in some runs and not in others, with a small heap limit too. There it is NOT JUDGED.
"""
import http.client
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

BLOCKS = 8
SETTLE = 0.5         # seconds before each sample: a request thread may still be closing its socket
SHELLS = ("cmd.exe", "sh", "bash", "dash", "zsh", "busybox")
HOME = ("127.0.0.1", "localhost", "::1")
# growth in the second half below this is noise: a clean Python server moved by 1 handle and 0.1 MB in 2,700 requests
FLOOR = {"handles": 5, "memory": 256 * 1024, "threads": 3}
LUMP = 1024 * 1024   # Python asks the system for small objects by the megabyte, so less than that may not show at all


class Gone(Exception):
    """The server is no longer there."""


# ---- one sample ----

def _windows(pids):
    import ctypes
    from ctypes import wintypes as w

    class Memory(ctypes.Structure):
        _fields_ = [("cb", w.DWORD), ("faults", w.DWORD)] + [(n, ctypes.c_size_t) for n in (
            "peak", "working", "a", "b", "c", "d", "pagefile", "peakfile", "private")]
    k, p = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("psapi", use_last_error=True)
    k.OpenProcess.restype, k.OpenProcess.argtypes = w.HANDLE, [w.DWORD, w.BOOL, w.DWORD]
    k.CloseHandle.argtypes = [w.HANDLE]
    k.GetProcessHandleCount.argtypes = [w.HANDLE, ctypes.POINTER(w.DWORD)]
    p.GetProcessMemoryInfo.argtypes = [w.HANDLE, ctypes.POINTER(Memory), w.DWORD]
    out = {}
    for pid in pids:
        h = k.OpenProcess(0x0410, False, pid)  # query and read
        if not h:
            continue
        try:
            n, m = w.DWORD(), Memory()
            m.cb = ctypes.sizeof(m)
            if k.GetProcessHandleCount(h, ctypes.byref(n)) and p.GetProcessMemoryInfo(h, ctypes.byref(m), m.cb):
                out[pid] = {"handles": n.value, "memory": m.private}
        finally:
            k.CloseHandle(h)
    return out


def _processes():
    """{pid: (parent, threads, program)} of every process on this computer; the program is '' on Linux, see _program."""
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes as w

        class Entry(ctypes.Structure):
            _fields_ = [("size", w.DWORD), ("usage", w.DWORD), ("pid", w.DWORD), ("heap", ctypes.c_size_t),
                        ("module", w.DWORD), ("threads", w.DWORD), ("parent", w.DWORD), ("base", w.LONG),
                        ("flags", w.DWORD), ("exe", w.WCHAR * 260)]
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateToolhelp32Snapshot.restype = w.HANDLE
        for f in (k.Process32FirstW, k.Process32NextW):
            f.argtypes = [w.HANDLE, ctypes.POINTER(Entry)]
        k.CloseHandle.argtypes = [w.HANDLE]
        snap, e, out = k.CreateToolhelp32Snapshot(2, 0), Entry(), {}
        e.size = ctypes.sizeof(e)
        try:
            more = k.Process32FirstW(snap, ctypes.byref(e))
            while more:
                out[e.pid] = (e.parent, e.threads, e.exe)
                more = k.Process32NextW(snap, ctypes.byref(e))
        finally:
            k.CloseHandle(snap)
        return out
    out = {}
    if os.path.isdir("/proc/self/fd"):
        for d in os.listdir("/proc"):
            if d.isdigit():
                try:
                    with open(f"/proc/{d}/stat", encoding="utf-8", errors="replace") as f:
                        rest = f.read().rpartition(")")[2].split()
                    out[int(d)] = (int(rest[1]), int(rest[17]), "")
                except (OSError, IndexError, ValueError):
                    pass
        return out
    for line in subprocess.run(["ps", "-axo", "pid=,ppid=,comm="], capture_output=True, text=True).stdout.splitlines():
        a = line.split(None, 2)
        out[int(a[0])] = (int(a[1]), 0, os.path.basename(a[2].strip()) if len(a) > 2 else "")
    return out


def _program(pid, table):
    try:
        return table[pid][2] or os.path.basename(os.readlink(f"/proc/{pid}/exe"))
    except OSError:
        return ""


def _unix(pids):
    out = {}
    for pid in pids:
        try:
            if os.path.isdir(f"/proc/{pid}/fd"):
                kb = 0
                with open(f"/proc/{pid}/status", encoding="utf-8", errors="replace") as f:
                    for line in f:
                        if line.startswith(("RssAnon:", "VmSwap:")):
                            kb += int(line.split()[1])
                out[pid] = {"handles": len(os.listdir(f"/proc/{pid}/fd")), "memory": kb * 1024}
            else:
                rss = subprocess.run(["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True).stdout.split()
                files = subprocess.run(["lsof", "-n", "-P", "-p", str(pid)], capture_output=True, text=True).stdout
                if rss:
                    out[pid] = {"handles": max(0, len(files.splitlines()) - 1), "memory": int(rss[0]) * 1024}
        except (OSError, ValueError):
            pass
    return out


def tree(root, table):
    """The process and everything below it."""
    found, new = {root}, [root]
    while new:
        parent = new.pop()
        for pid, row in table.items():
            if row[0] == parent and pid not in found:
                found.add(pid)
                new.append(pid)
    return found


def sample(root):
    table = _processes()
    if root not in table:
        raise Gone(f"process {root} is not running")
    got = (_windows if os.name == "nt" else _unix)(tree(root, table))
    if root not in got:
        raise Gone(f"process {root} cannot be read; it ended, or it belongs to another user")
    names = {pid: _program(pid, table) for pid in got}
    if len(got) > 1 and names[root].lower() in SHELLS:
        del got[root]  # the shell around the server: Windows ends three threads of it after 30 s, and 3 MB go with them
    python = [p for p in got if names[p].lower().startswith("python")]
    s = {"handles": sum(v["handles"] for v in got.values()), "memory": sum(got[p]["memory"] for p in python or got)}
    s["threads"] = sum(table[p][1] for p in got)
    s["programs"] = len(got)
    s["program"] = names[max(python or got, key=lambda p: got[p]["memory"])]
    s["others"] = sorted({names[p] or "?" for p in got} - {names[p] for p in python}) if python else []
    return s


# ---- the verdict ----

def judge(values, floor):
    """LEAK, LEVELS OFF, STEADY or UNSURE for the samples taken after each block."""
    drops = [i for i in range(1, len(values)) if values[i - 1] - values[i] >= floor]
    if len(drops) == 1:
        # One drop is a program that ended, a cache that was cleared, or the three helper threads that Windows ends in
        # each new program after 30 s. What is left behind goes on rising from there. Several drops are garbage.
        i = drops[0]
        values = values[:i] + [v + values[i - 1] - values[i] for v in values[i:]]
    half = len(values) // 2
    first, second = values[half] - values[0], values[-1] - values[half]
    late = values[half:]
    rises = sum(b > a for a, b in zip(late, late[1:]))
    if second < floor:
        return "LEVELS OFF" if first >= floor else "STEADY"
    # memory is handed out in lumps, so a slow leak shows as one step: not enough to call it, too much to pass
    if rises >= len(late) - 2 and second * 2 >= first:
        return "LEAK"
    return "UNSURE"


# ---- driving it ----

class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):
        return None


# no proxy, or the requests would not reach this computer; no redirect, or they could leave it
_open = urllib.request.build_opener(urllib.request.ProxyHandler({}), _Stay).open


def ask(url, timeout):
    """'' when answered, else what went wrong."""
    try:
        with _open(url, timeout=timeout) as r:
            r.read()
        return ""
    except urllib.error.HTTPError as e:
        with e:
            e.read()
        return "" if e.code < 400 else f"HTTP {e.code}"
    except (OSError, http.client.HTTPException) as e:
        return type(getattr(e, "reason", None) or e).__name__


def check(url):
    u = urllib.parse.urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError(f"--url needs a full address such as http://127.0.0.1:8000/, not {url}")
    if u.hostname not in HOME:
        raise ValueError(f"{u.hostname} is not this computer. The server's handles and memory can be read here only")


def drive(root, urls, cmd, first, n, end, cwd, errors):
    """One block of n requests (or runs of cmd), counted on from `first`. False when the time is up."""
    import shrink
    for i in range(first, first + n):
        left = end - time.monotonic()
        if left <= 0:
            return False
        if cmd:
            code = shrink.run(cmd, cwd, left, dict(os.environ))[1]
            if code == "timeout":
                return False
            wrong = f"exit code {code}" if code else ""
        else:
            url = urls[i % len(urls)]
            wrong = ask(url, min(left, 30))
            if wrong and not wrong.startswith("HTTP "):
                sample(root)  # Gone, when the server is; each request to a closed port takes two seconds on Windows
            if wrong and len(urls) > 1:
                wrong += " from " + url
        if wrong:
            errors[wrong] = errors.get(wrong, 0) + 1
    return True


def show(name, v):
    return f"{v / 1048576:.1f} MB" if name == "memory" else str(v)


def measure(root, urls, cmd, n, timeout, cwd):
    """(samples, requests made, errors, whether it ended in time)"""
    per = max(1, n // (BLOCKS + 1))
    end, errors, rows, made = time.monotonic() + timeout, {}, [], 0
    sample(root)
    for _ in range(BLOCKS + 1):
        if not drive(root, urls, cmd, made, per, end, cwd, errors):
            return rows, made, errors, False
        made += per
        time.sleep(SETTLE)
        rows.append(sample(root))
    return rows, made, errors, True


def report(rows, made, errors, as_json, allow, urls=()):
    per = made // (BLOCKS + 1)
    late = per * (BLOCKS - BLOCKS // 2)
    program = rows[-1]["program"]
    pages = len(urls or [1])
    unseen = {name: round((LUMP if name == "memory" else floor) * pages / late, 4) for name, floor in FLOOR.items()}
    short = unseen["handles"] >= 1
    out = {"requests": made, "failed": sum(errors.values()), "errors": errors, "program": program, "unseen_per_request": unseen, "samples": rows, "verdicts": {}}
    for name, floor in FLOOR.items():
        v = [r[name] for r in rows]
        blind = name == "memory" and not program.lower().startswith("python")
        out["verdicts"][name] = {"verdict": "NOT JUDGED" if blind else judge(v, floor), "first": v[0], "last": v[-1],
                                 "per_request": round((v[-1] - v[len(v) // 2]) / late, 4)}
    words = {v["verdict"] for v in out["verdicts"].values()}
    each = {u: sum(c for k, c in errors.items() if k.endswith(" from " + u)) for u in urls or ()}
    mostly = out["failed"] * 2 > made or any(c * 2 > made // len(each) for c in each.values())
    code = 2 if short else 1 if "LEAK" in words else 2 if "UNSURE" in words or (mostly and not allow) else 0
    out["exit"] = code
    if as_json:
        print(json.dumps(out, indent=2))
        return code
    for name, v in out["verdicts"].items():
        line = f"{v['verdict']:10} {name}: {show(name, v['first'])} -> {show(name, v['last'])}"
        if v["verdict"] in ("LEAK", "UNSURE"):
            each = v["per_request"]
            line += f", {each / 1024:.2f} KB" if name == "memory" else f", {each:g}"
            line += " for each request in the second half"
        print(line)
    print(f"{made} requests" + (f", {out['failed']} failed: " + ", ".join(f"{k} x{c}" for k, c in errors.items()) if errors else ""))
    print(f"Too small to see with -n {made}: {unseen['handles']:g} handles, {unseen['memory'] / 1024:.2f} KB or "
          f"{unseen['threads']:g} threads for each request" + (" to one of the pages." if pages > 1 else "."))
    if short:
        print(f"Too few requests for any verdict: a file left open by every request would not show. Use -n {90 * pages} or more.")
    if "LEAK" in words:
        print("Still rising at the end. A cache that is not full yet looks the same: if it has a limit, run past it with -n.")
    if "NOT JUDGED" in words:
        print(f"{program or 'This program'} may free memory whenever it likes, so its memory from outside proves nothing either way. "
              "Compare the heap after a forced collection, inside the program (Node: --expose-gc, gc(), process.memoryUsage()).")
    if rows[-1]["others"]:
        print(f"The memory is that of the Python programs. Not judged: {', '.join(rows[-1]['others'])}.")
    if "UNSURE" in words:
        print(f"UNSURE is no pass. Run it again with -n {made * 4}.")
    if mostly and not allow:
        print("More than half of the requests to a page failed, so this says nothing about the page you meant. "
              "Repair the address, or pass --errors-ok when the error path is what you test.")
    if min(r["programs"] for r in rows) != max(r["programs"] for r in rows):
        print("The server started or ended programs meanwhile; their handles and memory are in the sums.")
    return code


def main(a):
    import shrink
    import tw
    if bool(a.server) == bool(a.pid):
        raise ValueError("soak needs --server CMD --port N, or --pid P of a server that runs already")
    if bool(a.url) == bool(a.test_cmd):
        raise ValueError("soak needs --url URL (more than one is asked in turn), or --cmd CMD that asks the server once")
    if a.server and not a.port:
        raise ValueError("give --server its --port")
    if a.n < (BLOCKS + 1) * len(a.url or [1]) or a.timeout <= 0:
        raise ValueError(f"-n must be {BLOCKS + 1} or more for each --url, and --timeout above 0")
    for u in a.url or []:
        check(u)
    if a.server and a.url and a.port not in [urllib.parse.urlsplit(u).port for u in a.url]:
        raise ValueError(f"no --url goes to port {a.port}, so the server that is measured would never be asked")
    proc, end_all = None, lambda: None
    try:
        root = a.pid
        if a.server:
            if tw._port_open(a.port):
                print(f"soak: port {a.port} is already in use, so another server would answer", file=sys.stderr)
                return 2
            hold, end_all = shrink.leash() if os.name == "nt" else (lambda p: None, lambda: None)
            proc = tw._start_server(a.server, 2)  # what it prints must not end up in our report
            hold(proc)
            root, end = proc.pid, time.monotonic() + a.wait
            while not tw._port_open(a.port):
                if proc.poll() is not None or time.monotonic() > end:
                    print(f"soak: port {a.port} did not open: {a.server}", file=sys.stderr)
                    return 2
                time.sleep(0.2)
        rows, made, errors, ended = measure(root, a.url, a.test_cmd, a.n, a.timeout, a.dir)
        if not ended:
            print(f"soak: not done after {a.timeout:g} s ({made} of {a.n} requests), so no verdict. "
                  "Give it more --timeout, or fewer requests with -n", file=sys.stderr)
            return 3
        return report(rows, made, errors, a.json, a.errors_ok, a.url)
    except Gone as e:
        print(f"soak: the server went away: {e}", file=sys.stderr)
        return 2
    finally:
        if proc:
            tw._kill_tree(proc)
        end_all()
