# harvestwright: thermalctl https://github.com/ashishpatel26/thermalctl tier - 2026-12-22 (idea: a restore journal replayed after a crash; own code)
"""testwright undo: put swapped files back even when the run was killed.

A `finally` block does not run when the process is killed (a tool's time limit, a closed terminal, a power
cut), and the bytes it held are gone with it. So `save` writes both versions of every file into Git's own
folder for this worktree before the first one is swapped, and `put_back` drops that copy only when every
file is back. `lock` lets one run at a time read, swap and restore: a second one could read the first one's
old code and take it for the fix. The system frees the lock when a run dies, so only the copy stays behind.
"""
import contextlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

NAME = "testwright-oldfail"


def folder(cwd):
    return git_path("--absolute-git-dir", cwd) / NAME


def git_path(what, cwd):
    r = subprocess.run(["git", "rev-parse", what], cwd=cwd, capture_output=True)
    if r.returncode:
        raise ValueError("not a git repository")
    return Path(os.fsdecode(r.stdout).rstrip("\r\n"))  # bytes: Git writes UTF-8, a Windows locale reads cp1252


def same_tree(path, home):
    """The lock and the copy cover one working tree. A nested one or a submodule has its own."""
    if folder(next(p for p in path.parents if p.exists())) != home:
        raise ValueError(f"{path} belongs to another working tree: run oldfail with --dir inside that one")


@contextlib.contextmanager
def lock(cwd):
    """Hold this from before the first file is read until all are back. The lock file itself is never deleted."""
    with open(folder(cwd).with_name(NAME + ".lock"), "a+b") as fh:
        try:
            if os.name == "nt":
                import msvcrt
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as e:
            raise ValueError(f"another oldfail is running here ({e}); wait for it") from None
        yield


def check_free(cwd):
    if folder(cwd).exists():
        raise ValueError(f"an earlier oldfail here was cut off, so your files may still hold the old code. They are saved in "
                         f"{folder(cwd)}. Put them back with: tw.py oldfail --restore --dir {cwd}")


def _write(path, data):
    with open(path, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())


def _read(path):
    return path.read_bytes() if path.exists() else None


def _move(src, dst):
    """A folder comes or goes in one step. On Windows a virus scanner can hold it for a moment."""
    for wait in (0.1, 0.3, 1, None):
        try:
            return os.rename(src, dst)
        except PermissionError:
            if wait is None:
                raise
            time.sleep(wait)


def _rows(home):
    try:
        rows = json.loads((home / "files.json").read_text(encoding="utf-8"))
        if rows and all(row.keys() >= {"path", "mtime", "mode"} and row["has"] == [(home / f"{i}.{k}").exists() for k in ("now", "old")]
                        for i, row in enumerate(rows)):
            return [(Path(r["path"]), _read(home / f"{i}.now"), _read(home / f"{i}.old"), r["mtime"], r["mode"])
                    for i, r in enumerate(rows)]
    except (OSError, ValueError, TypeError, AttributeError, KeyError):
        pass
    raise ValueError(f"the list of saved files in {home} is damaged, so nothing was touched; your versions are the .now files there")


def save(cwd, files):
    """files: {path: (bytes now or None, bytes at REF or None)}. Swap nothing before this returns the list for `put_back`."""
    check_free(cwd)
    final = folder(cwd)
    for junk in final.parent.glob(NAME + "-*"):  # from a run killed while it wrote or deleted a copy
        shutil.rmtree(junk, ignore_errors=True)
    tmp = Path(tempfile.mkdtemp(prefix=NAME + "-", dir=final.parent))
    try:
        rows, mine = [], []
        for i, (path, versions) in enumerate(files.items()):
            for kind, data in zip(("now", "old"), versions):
                if data is not None:
                    _write(tmp / f"{i}.{kind}", data)
            st = path.stat() if path.exists() else None
            mine.append((path, *versions, st and st.st_mtime_ns, st and st.st_mode & 0o777))
            rows.append({"path": str(path), "mtime": mine[-1][3], "mode": mine[-1][4], "has": [data is not None for data in versions]})
        _write(tmp / "files.json", json.dumps(rows, indent=1).encode())
        _move(tmp, final)  # whole or absent, never half written
        return mine
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise


def put_back(home, mine=None):
    """(files put back, files left alone). mine: what `save` returned to the run that did the swap. It needs no copy on
    disk, and whatever is there now is its doing. Without it, a file that is neither version was edited since: it is
    left alone and the copy is kept."""
    done, left = [], []
    for i, (path, now, old, mtime, mode) in enumerate(_rows(home) if mine is None else mine):
        try:
            there = _read(path)
            if there not in (now, old) and mine is None:
                left.append(f"{path} was edited since; the saved version is {home / f'{i}.now'}")
                continue
            if now is None:
                path.unlink(missing_ok=True)
            else:
                if there != now:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(now)
                os.chmod(path, mode)
                os.utime(path, ns=(mtime, mtime))
            if there != now:
                done.append(str(path))
        except OSError as e:
            left.append(f"{path} could not be written ({e}); the saved version is {home / f'{i}.now'}")
    if not left and home.exists():
        gone = home.with_name(NAME + "-done")
        shutil.rmtree(gone, ignore_errors=True)
        try:
            _move(home, gone)  # first out of the way: half a copy must never be found
            shutil.rmtree(gone, ignore_errors=True)
        except OSError as e:
            left.append(f"nothing: every file is back, only the copy could not be removed ({e})")
    return done, left


def _say(text):
    enc = getattr(sys.stdout, "encoding", None) or "utf-8"
    print(text.encode(enc, "backslashreplace").decode(enc))  # a piped cp1252 cannot show every name


def restore(cwd):
    home = folder(cwd)
    if not home.exists():
        _say("nothing to put back")
        return 0
    done, left = put_back(home)
    for p in done:
        _say(f"put back   {p}")
    for p in left:
        _say(f"left alone {p}")
    if left:
        _say(f"sort these out by hand, then delete {home}")
    elif not done:
        _say("the files were already back")
    return 1 if left else 0
