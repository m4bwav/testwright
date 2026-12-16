# harvestwright: ishandutta2007-awesome-claude-skills https://github.com/ishandutta2007/Awesome-Claude-Skills tier - 2026-12-16
"""Test weight: how much of a repository is tests, and how many test lines a change adds.

Two signals that a suite grows faster than the code it guards, from the test-audit skill
in mblode/agent-skills (MIT, adapted there from OpenClaw's, MIT), found through the
Awesome-Claude-Skills list. Written fresh here.

1. Share: lines in the files git tracks, as tests (files named as tests), test support
   (the rest under a test, fixture, mock or snapshot folder) and implementation (source
   elsewhere). Flag when tests plus support pass --share percent of the three (50).
2. Budget, with --base REF: test and support lines added minus removed since the merge
   base, working and untracked files included. Flag past --cap (400).

Both are advisory and exit 0: a hard cap teaches whoever writes the tests to pack more
assertions into fewer lines. 50 and 400 are the source's defaults, not measured limits.
Tests inside source files count as implementation, so the share is then a floor; Rust
files with a `#[cfg(test)]` module are named in a note. Docs, config and binaries are not
counted; a `spec` or `specs` folder counts only for its code. Outside a git repository
every file on disk is counted and the output says so. Exit 2: usage error or git failed.
"""
import json
import os
import re
import subprocess
from pathlib import Path

CODE_EXT = {".py", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".cs", ".go", ".rs", ".java", ".kt",
            ".rb", ".php", ".swift", ".c", ".h", ".cc", ".cpp", ".hpp", ".lua", ".luau", ".gd", ".dart",
            ".scala", ".sh", ".ps1"}
TEST_NAME = re.compile(
    r"(test_[^/]*\.py|[^/]*_test\.(py|go|rb|rs|dart|cc|cpp|c)|[^/]*\.(test|spec|cy)\.[cm]?[jt]sx?"
    r"|[^/]*(Test|Tests|IT|Spec)\.(cs|java|kt|scala|swift|php)|[^/]*_spec\.rb|[^/]*\.spec\.luau?)$")
TEST_DIRS = {"test", "tests", "__tests__", "spec", "specs", "e2e", "fixtures", "__fixtures__", "mocks",
             "__mocks__", "__snapshots__", "testdata", "testutils", "test_utils", "test-utils"}
CODE_ONLY_DIRS = {"spec", "specs"}  # RSpec and Jasmine keep code here; other repos keep design docs
VENDOR_DIRS = {"node_modules", "vendor", "third_party", "dist", "build", ".git", ".venv", "venv",
               "__pycache__"}
MAX_BYTES = 5_000_000


def classify(rel):
    """'test', 'support', 'impl' or None for a path inside the repository (forward slashes)."""
    parts = rel.replace("\\", "/").split("/")
    name, dirs = parts[-1], [p.lower() for p in parts[:-1]]
    if any(d in VENDOR_DIRS for d in dirs):
        return None
    code = os.path.splitext(name)[1].lower() in CODE_EXT
    in_test_dir = any(d in TEST_DIRS and (code or d not in CODE_ONLY_DIRS) for d in dirs)
    if code and (TEST_NAME.match(name) or "__tests__" in dirs):
        return "test"
    if name.endswith(".rs") and dirs[-1:] == ["tests"]:  # Cargo: each file right under tests/ is a test crate
        return "test"
    if in_test_dir or name.endswith(".snap") or name == "conftest.py":
        return "support"
    return "impl" if code else None


def read_text(path):
    """Bytes of a text file; None for a binary, a link, a missing or an oversized file."""
    p = Path(path)
    if p.is_symlink() or not p.is_file() or p.stat().st_size > MAX_BYTES:
        return None
    data = p.read_bytes()
    return None if b"\0" in data[:8000] else data


def count_lines(path):
    data = read_text(path)
    if data is None:
        return None
    return data.count(b"\n") + (1 if data and not data.endswith(b"\n") else 0)


def _git(root, *args):
    r = subprocess.run(["git", "-C", str(root), *args], capture_output=True)
    if r.returncode:
        return None
    return r.stdout.decode("utf-8", errors="replace")


def listed(root):
    """(paths relative to root, True when git listed them). Outside git: every file on disk."""
    out = _git(root, "ls-files", "-z")
    if out is not None:
        return [p for p in out.split("\0") if p], True
    found = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in VENDOR_DIRS and not d.startswith(".")]
        for f in filenames:
            found.append(os.path.relpath(os.path.join(dirpath, f), root).replace(os.sep, "/"))
    return sorted(found), False


def measure(root, top=5):
    paths, from_git = listed(root)
    groups = {k: {"lines": 0, "files": 0} for k in ("test", "support", "impl")}
    heavy, inline = [], 0
    for rel in paths:
        kind = classify(rel)
        if not kind:
            continue
        data = read_text(Path(root) / rel)
        if data is None:
            continue
        n = data.count(b"\n") + (1 if data and not data.endswith(b"\n") else 0)
        if kind == "impl" and rel.endswith(".rs") and b"#[cfg(test)]" in data:
            inline += 1
        groups[kind]["lines"] += n
        groups[kind]["files"] += 1
        if kind != "impl":
            heavy.append({"file": rel, "kind": kind, "lines": n})
    guard = groups["test"]["lines"] + groups["support"]["lines"]
    total = guard + groups["impl"]["lines"]
    heavy.sort(key=lambda h: (-h["lines"], h["file"]))
    return {"tracked_by_git": from_git, "test": groups["test"], "support": groups["support"],
            "implementation": groups["impl"], "inline_test_files": inline,
            "share_pct": round(100.0 * guard / total, 1) if total else None, "heaviest": heavy[:top]}


def budget(root, base):
    """Net test and support lines since the merge base with `base`; None when git cannot diff."""
    if base.startswith("-"):  # git would read it as an option, not a ref
        return None
    mb = _git(root, "merge-base", base, "HEAD")
    ref = mb.strip() if mb and mb.strip() else base
    # -z: one NUL-ended record per file, so names git would otherwise quote stay whole
    diff = _git(root, "diff", "--numstat", "-z", "--no-renames", "--relative", ref, "--")
    if diff is None:
        return None
    rows = []
    for record in diff.split("\0"):
        cols = record.split("\t", 2)
        if len(cols) == 3 and cols[0].isdigit() and cols[1].isdigit():
            rows.append((int(cols[0]), int(cols[1]), cols[2]))
    for rel in (_git(root, "ls-files", "-z", "--others", "--exclude-standard") or "").split("\0"):
        n = count_lines(Path(root) / rel) if rel else None
        if n:
            rows.append((n, 0, rel))
    out = {"base": base, "tests_added": 0, "tests_removed": 0, "implementation_added": 0,
           "implementation_removed": 0}
    for added, removed, rel in rows:
        kind = classify(rel)
        if kind:
            group = "implementation" if kind == "impl" else "tests"
            out[group + "_added"] += added
            out[group + "_removed"] += removed
    out["tests_net"] = out["tests_added"] - out["tests_removed"]
    return out


def run(root, base, cap, share, top, as_json):
    root = Path(root)
    if not root.is_dir():
        raise ValueError(f"{root} is not a folder")
    rep = measure(root, top)
    rep["share_flag_pct"] = share
    flags = []
    if rep["share_pct"] is not None and rep["share_pct"] > share:
        flags.append("share")
    if base:
        b = budget(root, base)
        if b is None:
            raise ValueError(f"git could not diff against {base} in {root}")
        b["cap"] = cap
        rep["change"] = b
        if b["tests_net"] > cap:
            flags.append("budget")
    rep["flags"] = flags
    if as_json:
        print(json.dumps(rep, indent=2))
        return 0
    if not rep["tracked_by_git"]:
        print("not a git repository: counted every file on disk, generated and ignored files included")
    for key, label in (("test", "tests"), ("support", "test support"), ("implementation", "implementation")):
        print(f"{label:15s}{rep[key]['lines']:9d} lines in {rep[key]['files']} file(s)")
    if rep["share_pct"] is None:
        print("no source or test files counted")
    else:
        print(f"tests plus support: {rep['share_pct']}% of counted lines (flag above {share:g}%)")
    if rep["inline_test_files"]:
        print(f"note: {rep['inline_test_files']} implementation file(s) hold inline tests (#[cfg(test)]); "
              "their test lines count as implementation, so the share is a floor")
    for h in rep["heaviest"]:
        print(f"  {h['lines']:7d}  {h['kind']:7s}  {h['file']}")
    if base:
        b = rep["change"]
        print(f"since {base}: test and support lines +{b['tests_added']} -{b['tests_removed']}, "
              f"net {b['tests_net']:+d} (cap {cap}); implementation +{b['implementation_added']} "
              f"-{b['implementation_removed']}")
    if "share" in flags:
        print("FLAG share: tests and support outweigh the code; read the heaviest files before adding more "
              "(references/quality.md, Pruning)")
    if "budget" in flags:
        print("FLAG budget: delete or merge tests elsewhere in this change, or say why it needs this many")
    return 0
