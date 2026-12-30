"""testwright lost: Python tests that are written down and that nothing runs.

A suite loses a test without a sound: the file is missing from a list kept by hand, the name is not one the runner looks for,
or a second test of the same name takes its place. The run stays green. This reads the commands of the CI workflows (or --cmd),
follows them through make, tox, nox and scripts, and compares what they reach with what is there. Nothing is executed.
"""
# Idea: Gerard Meszaros, xUnit Test Patterns (2007), ch. 17, "Lost Test". Own code.
import ast
import fnmatch
import json
import re
import subprocess
import sys
import warnings
from pathlib import Path

ASIDE = re.compile(r"(?:^|/)(?:(?:__)?fixtures?(?:__)?|test_?data|data|cases|corpus|samples|examples?|templates?|snapshots|vendor|vendored|_vendor|third_party|node_modules|site-packages|build|dist)/", re.I)
FOLLOW = re.compile(r"\.(?:sh|bash|py|ps1|bat|cmd|ya?ml|toml|ini|cfg|mk|just)$|(?:^|/)(?:[Mm]akefile|[Jj]ustfile|GNUmakefile)$")
TOOLS = {"tox": ("tox.ini", "tox.toml", "pyproject.toml", "setup.cfg"), "nox": ("noxfile.py",), "make": ("Makefile", "makefile", "GNUmakefile"), "just": ("justfile", "Justfile"),
         "hatch": ("pyproject.toml", "hatch.toml"), "pdm": ("pyproject.toml",), "poe": ("pyproject.toml",), "invoke": ("tasks.py",), "inv": ("tasks.py",), "npm": ("package.json",),
         "pixi": ("pixi.toml", "pyproject.toml"), "pnpm": ("package.json",), "yarn": ("package.json",), "bun": ("package.json",)}
COMMON = re.compile(r"(?:tests?|testing|src|lib|bin|scripts|tools|unit|integration|functional|e2e|core|utils?|python|py|api|cli|app|common)$|\.", re.I)
RUNNER = re.compile(r"(?<![\w./-])(?:(?P<pytest>pytest|py\.test)|(?P<unittest>unittest)|(?P<django>manage\.py[\"']?,? +[\"']?test\b|django-admin +test\b))(?![\w-]|\.(?!\s|$)|[=<>~!]=|\[)(?P<args>[^\n;&|#]*)")
INSTALL = re.compile(r"\b(?:pip3?|pipx|uv pip|uv|poetry|conda|mamba|apt(?:-get)?|brew|pdm)\s+(?:install|add)\b|\.(?:conda_)?install\(|^\s*(?:- )?(?:name|uses|key|description|deps|dependencies)\s*[:=]", re.I)
WITH = r"(?:--(?:with|with-editable|with-requirements|python|group|extra|from|index|project|directory)|-p)"                  # options of uv that take a word
STARTER = r"(?:^|run:|&&|;|\||[\"'])\s*(?:sudo |(?:uvx|pipx run|uv run|uv tool run|poetry run|python[\d.]* -m)(?: +WITH +\S+| +(?!WITH )--?[\w-]+(?:=\S+)?)* +|[\w./-]*/)?%s(?![\w.=:-])".replace("WITH", WITH)
CD = re.compile(r"(\(\s*)?(?:^|(?<=[\s;&(\"']))(?:(?:cd|pushd)\s+[\"']?([\w./-]+|\$\{?GITHUB_WORKSPACE\}?|\$\{\{ *github\.workspace *\}\})|(popd)\b)")
OPTIONS = re.compile(r"\$[({]*(?:[@*]|\w*(?:args?|opts|options|flags)\b)[)}]*$|\$\{\{[\w.-]*(?:args?|opts|options|flags)\}\}$", re.I)  # more options from outside, not a place
TAKES = {"--cov", "-k", "-m", "-n", "-p", "-c", "-o", "-W", "-r", "--maxfail", "--tb", "--cov-report", "--cov-config", "--junitxml", "--junit-xml", "--durations", "--rootdir", "--timeout", "--dist", "--log-level",
         "--basetemp", "--ignore", "--ignore-glob", "--deselect", "--color", "--reruns", "-t", "--numprocesses", "--import-mode", "--confcutdir", "--splits", "--group"}


def tracked(root):
    r = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"], capture_output=True, stdin=subprocess.DEVNULL)
    if r.returncode == 0 and r.stdout:
        return sorted({f for f in r.stdout.decode("utf-8", "replace").split("\0") if f and (root / f).is_file()})
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file() and not any(q.startswith(".") and q != ".github" for q in p.relative_to(root).parts))


class Repo:
    def __init__(self, root):
        self.root, self.files, self.cache = Path(root), tracked(Path(root)), {}
        self.known = set(self.files)
        self.dirs = {"/".join(f.split("/")[:i]) for f in self.files for i in range(1, f.count("/") + 1)} | {""}

    def text(self, f):
        if f not in self.cache:
            try:
                self.cache[f] = (self.root / f).read_bytes().decode("utf-8-sig", "replace").replace("\r\n", "\n")
            except OSError:
                self.cache[f] = ""
        return self.cache[f]


def norm(base, path):
    """path seen from base, without . and ..; None when it leaves the repository"""
    out = [p for p in base.split("/") if p]
    for p in path.replace("\\", "/").split("/"):
        if p == "..":
            if not out:
                return None
            out.pop()
        elif p not in ("", "."):
            out.append(p)
    return "/".join(out)


def steps(text, base=""):
    """(folder, piece of text) for each step of a workflow; a script or a makefile is one piece"""
    lines, out = text.split("\n"), []
    for n in lines + ["- "]:
        if re.match(r"\s*- ", n) or not out:
            out.append([])
        out[-1].append(n)
    for part in out:
        body = "\n".join(part)
        m = re.search(r"working-directory:\s*[\"']?([\w./-]+)", body)
        yield (norm(base, m.group(1)) or "") if m else base, body


def cut(text):
    """one command per line: joined over a backslash, without comments"""
    text = re.sub(r"\\\n\s*", " ", text)
    return [line for line in text.split("\n") if not line.lstrip().startswith(("#", "//", "rem ", "::"))]


def words(args):
    """arguments of a command, also when they stand in a list as in a noxfile"""
    args = re.sub(r"\{posargs:?([^{}]*)\}", r"\1", re.sub(r"\{(?:tox_?root|toxinidir)\}/?", "", re.sub(r"\$\{\{\s*([^{}]*?)\s*\}\}", lambda m: "${{%s}}" % m.group(1).replace(" ", ""), args)))
    return [w for w in (q.strip("\"'`,()[]") for q in args.split()) if w]


def reach(repo, seeds):
    """(commands, text): every test command found from the seeds, as (runner, folder, args), and all the text that was read"""
    todo, seen, commands, texts, unsure = list(seeds), set(), [], [], set()
    while todo:
        name, base, text = todo.pop()
        texts.append((name, text))
        config = name.endswith((".toml", ".cfg", ".ini", ".json"))
        for where, part in steps(text, base) if name.endswith((".yml", ".yaml")) else [(base, text)]:
            key, stays, before = "", where, [where]                                            # a step and a shell script keep the folder for the next line
            for line in cut(part):
                here, inner = stays if name.endswith((".yml", ".yaml", ".sh", ".bash")) else where, False
                for m in CD.finditer(line):
                    to = m.group(2) or "-"
                    to = before[-1] if to == "-" else "" if "$" in to else norm(here, to)
                    inner = inner or bool(m.group(1))                                  # (cd x && y) ends with its bracket
                    if to in repo.dirs:
                        before.append(here)
                        here = to
                stays = stays if inner else here
                key = (re.match(r"\s*([\w.-]+)\s*=", line) or [0, key])[1]                 # a word alone is a package under deps, a command under commands
                if INSTALL.search(line) and not re.search(r"&&|;", line):
                    continue
                spans = []
                for m in RUNNER.finditer(line):
                    if INSTALL.search(line[:m.start()].split("&&")[-1].split(";")[-1]):
                        continue
                    if name.endswith(".py") and not re.search(r"[\"'](?:-m[\"'], *[\"'])?(?:pytest|unittest)|(?:pytest|unittest)[\"' ]", line):
                        continue                                                       # an import, not a command
                    if re.match(r"\s*(?:import|from)\s", line) or (config and not key.startswith("command") and re.match(r"\s*[\"']?\w[\w-]*[\"']?\s*[:=]?\s*$", line)):
                        continue
                    spans.append(m.span())
                    commands.append((m.lastgroup and next(k for k in ("pytest", "unittest", "django") if m.group(k)), here, words(m.group("args")), name))
                for tool, files in TOOLS.items():
                    if re.search(STARTER % tool, line):
                        found = [norm(here, f) for f in files if norm(here, f) in repo.known]
                        if not found:
                            unsure.add(tool)
                        for f in found:
                            if f not in seen:
                                seen.add(f)
                                todo.append((f, here, repo.text(f)))
                for m in re.finditer(r"[\w./\\-]+", line):
                    f = norm(here, m.group(0)) if len(m.group(0)) < 300 else None
                    f = f if f in repo.known else norm("", m.group(0)) if len(m.group(0)) < 300 else None
                    if f in repo.known and f.endswith(".py") and any(a <= m.start() < b for a, b in spans):
                        continue                                                       # the runner loads it, python does not start it
                    if f in repo.known and f not in seen and not name.endswith(".toml") and (FOLLOW.search(f) or repo.text(f).startswith("#!")):
                        seen.add(f)
                        todo.append((f, here, repo.text(f)))
    return commands, texts, unsure


def config(repo, base):
    """what pytest is told in its configuration: patterns for files, classes and functions, and where to look"""
    out = {"python_files": ["test_*.py", "*_test.py"], "python_classes": ["Test"], "python_functions": ["test"], "testpaths": [], "norecursedirs": []}
    while True:
        for f in ("pytest.ini", "pyproject.toml", "tox.ini", "setup.cfg", "pytest.toml", ".pytest.ini"):
            text = repo.text(f if not base else base + "/" + f) if (f if not base else base + "/" + f) in repo.known else ""
            m = re.search(r"^\[(?:tool\.pytest(?:\.ini_options)?|tool:pytest|pytest)\]\s*\n(.*?)(?=^\[|\Z)", text, re.S | re.M)
            if m:
                for key in out:
                    v = re.search(r"^%s\s*=\s*(\[[^\]]*\]|.*(?:\n[ \t]+.*)*)" % key, m.group(1), re.M)
                    if v:
                        body = re.sub(r"(?m)#.*$", "", v.group(1))
                        out[key] = re.findall(r"[\"']([^\"']+)[\"']", body) if body.lstrip()[:1] in "[\"'" else body.split()
                return out, base
        if not base:
            return out, ""
        base = base.rpartition("/")[0]


def under(f, d):
    return not d or f == d or f.startswith(d + "/")


def reached(repo, command, f):
    """does this command come to the file f?"""
    runner, base, args, _ = command
    name = f.rsplit("/", 1)[-1]
    places, skip, i = [], [], 0
    if runner == "unittest":
        opts = {"-s": "", "-p": "test*.py"}
        disc = "discover" in args or not [a for a in args if not a.startswith("-")]
        args = [q for a in args for q in ([a[:2], a[2:]] if re.match(r"-[spt][^=]", a) else [a])]      # -stests is -s tests
        while i < len(args):
            key, eq, value = args[i].partition("=")
            key = {"--start-directory": "-s", "--pattern": "-p", "--top-level-directory": "-t"}.get(key, key)
            if key in ("-s", "-p", "-t", "-k"):
                if not eq:
                    i += 1
                    value = args[i] if i < len(args) else ""
                opts[key] = value
            elif args[i] != "discover" and not args[i].startswith("-"):
                places.append(args[i])
            i += 1
        if not disc:
            stem = f[:-3].replace("/", ".")
            return any("$" in p or f == norm(base, p) or (stem + ".").startswith((norm(base, "") + "." if base else "") + p + ".") or (p + ".").startswith(stem + ".") for p in places)
        start = opts["-s"] or (places[0] if places else "")
        pattern = opts["-p"] if opts["-s"] or len(places) < 2 else places[1]
        top = norm(base, start.replace(".", "/") if "/" not in start and norm(base, start) not in repo.dirs else start) if "$" not in start else base
        if top is None or not under(f, top) or not (fnmatch.fnmatch(name, pattern) or "$" in pattern):
            return False
        between = f[len(top) + 1 if top else 0:].split("/")[:-1]
        return all((top + "/" if top else "") + "/".join(between[:k + 1]) + "/__init__.py" in repo.known for k in range(len(between)))
    if runner == "django":
        return under(f, base) and fnmatch.fnmatch(name, "test*.py")
    told, home = config(repo, base)
    while i < len(args):
        a = args[i]
        key, eq, value = a.partition("=")
        if key in ("--ignore", "--ignore-glob"):
            if not eq:
                i += 1
                value = args[i] if i < len(args) else ""
            skip.append(norm(base, value) or "")
        elif key in TAKES and not eq:
            i += 0 if key == "--cov" and args[i + 1:i + 2] and args[i + 1].startswith("-") else 1       # --cov may stand alone
        elif not a.startswith("-") and not OPTIONS.match(a):
            path = a.split("::")[0]
            open_end = re.search(r"[${*]", path)
            path = path[:open_end.start()].rpartition("/")[0] if open_end else path
            path = norm(base, path)
            if path is not None and (path in repo.dirs or path in repo.known) and (path or open_end or a in (".", "./")):
                places.append(path)
        i += 1
    if any(under(f, s) or fnmatch.fnmatch(f, s) for s in skip if s):
        return False
    if f in places:
        return True
    if not places:
        for p in told["testpaths"] if base == home else []:
            stem = norm(home, re.split(r"[*?\[]", p)[0].rpartition("/")[0] if re.search(r"[*?\[]", p) else p)
            if stem is not None and stem in repo.dirs | repo.known:
                places.append(stem)
        places = places or [base]
    inner = f.split("/")[:-1]
    if any(fnmatch.fnmatch(d, p) for d in inner for p in told["norecursedirs"]):
        return False
    return any(under(f, p) for p in places) and any(fnmatch.fnmatch(name, p) or fnmatch.fnmatch("/" + f, "*/" + p) for p in told["python_files"])


def tests_in(tree):
    """(functions at the top, classes with test methods, names defined twice in one place)"""
    funcs, classes, twice = [], [], []
    for scope in [tree] + [c for c in ast.walk(tree) if isinstance(c, ast.ClassDef)]:
        seen = {}
        for n in scope.body:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                plain = all(re.match(r"(?:pytest\.mark|mark|mock|patch|unittest|skip|parametri|given|settings|asyncio|override)", ast.unparse(d) if hasattr(ast, "unparse") else "mark") for d in n.decorator_list)
                test = re.match(r"[Tt]est" if isinstance(n, ast.ClassDef) else "test", n.name) and plain and not (isinstance(n, ast.ClassDef) and scope is not tree)
                if test and n.name in seen:
                    between = [m for m in scope.body if seen[n.name] < m.lineno < n.lineno and not isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
                    if not any(isinstance(x, ast.Name) and x.id == n.name for m in between for x in ast.walk(m)):
                        twice.append((n.name if scope is tree else scope.name + "." + n.name, seen[n.name], n.lineno))
                if test:
                    seen[n.name] = n.lineno
                    if scope is tree and not isinstance(n, ast.ClassDef):
                        funcs.append(n)
        if scope is not tree and scope in tree.body and any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test") for n in scope.body):
            classes.append(scope)
    return funcs, classes, twice


def look(root, given=()):
    repo = Repo(root)
    flows = [f for f in repo.files if re.match(r"\.github/(?:workflows|actions)/.*\.ya?ml$|\.gitlab-ci\.yml$|azure-pipelines.*\.ya?ml$|\.circleci/config\.ya?ml$|\.travis\.yml$|appveyor\.yml$|\.appveyor\.yml$", f)]
    seeds = [("--cmd", "", c) for c in given] or [(f, "", repo.text(f)) for f in flows]
    commands, texts, unsure = reach(repo, seeds)
    source = "--cmd" if given else "CI" if flows else "no CI"
    if not given and not commands and not flows:
        commands = [("pytest", "", [], "assumed")]
    ran = {t[0] for t in texts}
    for f in repo.files:                                                               # what conftest names is dealt with on purpose
        if f.endswith("conftest.py"):
            texts.append((f, repo.text(f)))
    out = {"source": source, "commands": sorted({" ".join([c[0]] + c[2]) + (" (in %s)" % c[1] if c[1] else "") for c in commands}), "unsure": sorted(unsure), "not_run": [], "twice": [], "not_seen": [], "files": 0}
    trees = {}
    for f in repo.files:
        base = f.rsplit("/", 1)[-1]
        if f.endswith(".py") and base != "conftest.py" and not ASIDE.search(f) and (re.search(r"^test|_tests?\.py$", base) or re.search(r"(?:^|/)tests?/", f)):
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")                                    # a bad escape in somebody's file is not our subject
                    tree = ast.parse(repo.text(f))
            except (SyntaxError, ValueError, RecursionError):
                continue
            funcs, classes, twice = tests_in(tree)
            if funcs or classes:
                trees[f] = (tree, funcs, classes, twice)
    bases = {ast.unparse(b).split(".")[-1].split("[")[0] if hasattr(ast, "unparse") else getattr(b, "id", getattr(b, "attr", "")) for t in trees.values() for c in ast.walk(t[0]) if isinstance(c, ast.ClassDef) for b in c.bases}
    listed, folders = {}, {}

    def note(name, text):                                                              # files by any mention, folders only in quotes or in a path
        for w in set(re.findall(r"[\w-]+", re.sub(r"\b(?:def|class)\s+\w+", "", text))):  # a test method may bear the name of a file
            listed.setdefault(w, set()).add(name)
        for quoted in re.findall(r"[\"']([\w./-]{1,200})[\"']", text) + re.findall(r"[\w.-]+(?:/[\w.-]+)+", text):
            for w in quoted.split("/"):
                folders.setdefault(w, set()).add(name)
    for name, text in texts:
        note(name, text)
    grown = True
    by = {}
    while grown:                                                                       # a test file that is run and names another one runs it
        grown = False
        for f in trees:
            if f in by:
                continue
            hits = [c for c in commands if reached(repo, c, f)]
            stem = f.rsplit("/", 1)[-1][:-3]
            stem = f.split("/")[-2] if stem == "__init__" and "/" in f else stem
            named = listed.get(stem, set()) - {f}
            named = named or {n for d in f.split("/")[:-1] if not COMMON.match(d) for n in folders.get(d, ())}
            if hits or named:                                                          # to be named by the command that runs it says nothing more
                by[f] = {c[0] for c in hits} | ({"named"} if named - {c[3] for c in hits} else set())
                note(f, repo.text(f))
                grown = True
    direct = sorted(f for f in ran if f in trees)                                      # test files that a command starts by name
    out["files"], can = len(trees), bool(commands or direct)
    out["commands"] = (out["commands"] + ["python " + f for f in direct])
    for f, (tree, funcs, classes, twice) in sorted(trees.items()):
        test = bool(re.search(r"^test|_tests?\.py$", f.rsplit("/", 1)[-1]) or re.search(r"^\s*(?:import|from) (?:pytest|unittest)\b", repo.text(f), re.M))
        if f in by or test:                                                            # else it may be sample code that a test reads
            out["twice"] += [{"file": f, "name": n, "line": a, "again": b} for n, a, b in twice]
        count = len(funcs) + sum(1 for c in classes for n in c.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test"))
        if f not in by:
            if can and test:
                out["not_run"].append({"file": f, "tests": count})
            continue
        how, text = by[f], repo.text(f)
        told = config(repo, f.rpartition("/")[0])[0]
        if how == {"unittest"} and funcs and "load_tests" not in text and "FunctionTestCase" not in text:
            out["not_seen"].append({"file": f, "tests": len(funcs), "line": funcs[0].lineno, "why": "unittest does not run plain functions"})
        if how == {"pytest"}:
            for c in classes:
                own = [n for n in c.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test")]
                if c.name in bases or c.decorator_list or re.search(r"\b__test__\b", text):
                    continue
                kin = [b for b in c.bases if not (isinstance(b, ast.Name) and b.id == "object")]
                fits = any(c.name.startswith(p) or fnmatch.fnmatch(c.name, p) for p in told["python_classes"])
                if not kin and not fits:
                    out["not_seen"].append({"file": f, "tests": len(own), "line": c.lineno, "why": "pytest passes over class %s: the name does not begin with %s" % (c.name, " or ".join(told["python_classes"]))})
                elif not kin and any(isinstance(n, ast.FunctionDef) and n.name in ("__init__", "__new__") for n in c.body):
                    out["not_seen"].append({"file": f, "tests": len(own), "line": c.lineno, "why": "pytest passes over class %s: it has a constructor" % c.name})
        if how == {"named"} and f in ran and funcs and not re.search(r"unittest\.main|pytest\.main|globals\(\)|locals\(\)|\bdir\(|vars\(|__main__\b.*\bimport|getmembers|load_tests|loadTests|defaultTestLoader|FunctionTestCase", text):
            for n in funcs:
                if len(re.findall(r"\b%s\b" % re.escape(n.name), text)) == 1 and not n.decorator_list:
                    out["not_seen"].append({"file": f, "tests": 1, "line": n.lineno, "why": "nothing calls %s: the file runs as a script, and no test runner comes to it" % n.name})
    return out


def main(a):
    root = Path(a.dir)
    if not root.is_dir():
        print("lost: no such folder: %s" % a.dir, file=sys.stderr)
        return 2
    out = look(root, a.test_cmd or ())
    found = len(out["not_run"]) + len(out["twice"]) + len(out["not_seen"])
    if a.json:
        print(json.dumps(out, indent=1))
        return 1 if found else 0 if out["files"] and out["commands"] else 2
    if not out["files"]:
        print("lost: no Python tests here")
        return 2
    for r in out["not_run"]:
        print("NOT RUN    %s: %d test%s; no command below comes to this file" % (r["file"], r["tests"], "" if r["tests"] == 1 else "s"))
    for r in out["twice"]:
        print("TWICE      %s:%d %s is defined again in line %d; only the second one runs" % (r["file"], r["line"], r["name"], r["again"]))
    for r in out["not_seen"]:
        print("NOT SEEN   %s:%d %d test%s: %s" % (r["file"], r["line"], r["tests"], "" if r["tests"] == 1 else "s", r["why"]))
    print("%d test files, %d findings. %s" % (out["files"], found, {"CI": "Commands found from the CI workflows:", "--cmd": "Commands:", "no CI": "No CI workflow here, so taken as if this ran (give --cmd for another):"}[out["source"]]))
    for c in out["commands"][:12]:
        print("  " + c[:160])
    if len(out["commands"]) > 12:
        print("  and %d more" % (len(out["commands"]) - 12))
    if not out["commands"]:
        print("  none for Python tests, so files that nothing runs are not listed; name one with --cmd")
    if out["unsure"] and not out["commands"]:
        print("  not followed, for want of its file: %s" % ", ".join(out["unsure"]))
    return 1 if found else 0 if out["commands"] else 2
