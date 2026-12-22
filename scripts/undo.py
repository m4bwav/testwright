# harvestwright: thermalctl https://github.com/ashishpatel26/thermalctl tier - 2026-12-22 (idea: a restore journal replayed after a crash; own code)
"""testwright undo: put swapped files back even when the run was killed.

A `finally` block does not run when the process is killed (a tool's time limit, a closed terminal, a power
cut), and the bytes it held are gone with it. So `save` writes both versions of every file into Git's own
folder for this worktree before the first one is swapped, and `put_back` deletes that copy only when every
file is back. A second run finds the copy and stops: two would overwrite each other's files.
"""
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

NAME = "testwright-oldfail"


def folder(cwd):
    r = subprocess.run(["git", "rev-parse", "--absolute-git-dir"], cwd=cwd, capture_output=True, text=True)
    if r.returncode:
        raise ValueError("not a git repository")
    return Path(r.stdout.strip()) / NAME


def check_free(cwd):
    if folder(cwd).exists():
        raise ValueError(f"an earlier oldfail here was cut off, so your files may still hold the old code. They are saved in "
                         f"{folder(cwd)}. If no other oldfail is running, put them back with: tw.py oldfail --restore --dir {cwd}")


def _write(path, data):
    with open(path, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())


def _read(path):
    return path.read_bytes() if path.exists() else None


def save(cwd, files):
    """files: {path: (bytes now or None, bytes at REF or None)}. Nothing may be swapped before this returns."""
    check_free(cwd)
    final = folder(cwd)
    tmp = Path(tempfile.mkdtemp(prefix=NAME + "-", dir=final.parent))
    try:
        rows = []
        for i, (path, versions) in enumerate(files.items()):
            for kind, data in zip(("now", "old"), versions):
                if data is not None:
                    _write(tmp / f"{i}.{kind}", data)
            st = path.stat() if path.exists() else None
            rows.append({"path": str(path), "mtime": st and st.st_mtime_ns, "mode": st and st.st_mode & 0o777})
        _write(tmp / "files.json", json.dumps(rows, indent=1).encode())
        os.rename(tmp, final)  # whole or absent, never half written
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise


def put_back(cwd, own=False):
    """(files put back, files left alone). own: this run did the swap, so whatever is there now is its doing.
    Otherwise a file that is neither version was edited since and is left alone, and the copy is kept."""
    home = folder(cwd)
    if not home.exists():
        return [], []
    done, left = [], []
    for i, row in enumerate(json.loads((home / "files.json").read_text(encoding="utf-8"))):
        path, now, old = Path(row["path"]), _read(home / f"{i}.now"), _read(home / f"{i}.old")
        try:
            there = _read(path)
            if there not in (now, old) and not own:
                left.append(f"{path} was edited since; the saved version is {home / f'{i}.now'}")
                continue
            if now is None:
                path.unlink(missing_ok=True)
            else:
                if there != now:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(now)
                os.chmod(path, row["mode"])
                os.utime(path, ns=(row["mtime"], row["mtime"]))
            if there != now:
                done.append(str(path))
        except OSError as e:
            left.append(f"{path} could not be written ({e}); the saved version is {home / f'{i}.now'}")
    if not left:
        shutil.rmtree(home)
    return done, left


def restore(cwd):
    if not folder(cwd).exists():
        print("nothing to put back")
        return 0
    done, left = put_back(cwd)
    for p in done:
        print(f"put back   {p}")
    for p in left:
        print(f"left alone {p}")
    if left:
        print(f"sort these out by hand, then delete {folder(cwd)}")
    elif not done:
        print("the files were already back")
    return 1 if left else 0
