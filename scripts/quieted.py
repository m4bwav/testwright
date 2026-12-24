"""testwright quieted: what a change did to make a check say less.

A check turns green when the fault is repaired, and also when somebody tells the check to look away: a `# noqa`, a skipped
test, `|| true` behind the command, a step commented out. The summary of the check looks the same. The n8n project keeps a
review rule for this, because its own baselines cannot tell the two apart; this reads the diff for it. It sees text only:
whether the finding deserved silence is for the reader. The settings of a check (rule levels, ignore lists, baselines) are not read.
"""
# harvestwright: n8n-io-n8n https://github.com/n8n-io/n8n tier - 2026-12-23 (idea from its review rule on ratchets and allowlists; own code)
import functools
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

import weight

# a directive opens its comment: "# noqa" counts, "# a noqa hides this" does not
COMMENT = re.compile(r"(?:#|//|/\*\*?|^\s*\*|<!--|(?:^|(?<=\s))--(?=[ !]))\s{0,20}(?P<what>(?:ruff: ?|flake8: ?)?noqa\b(?:: ?[A-Z]+\d+(?:[, ]+[A-Z]+\d+)*)?|(?:type|pyright|ty|pyre): ?ignore\b(?:\[[^\]\n]{0,200}\])?|pyre-(?:ignore|fixme)\b"
                     r"|mypy: ?(?:ignore-errors|disable-error-code)|pylint: ?(?:disable|skip-file)[\w-]*(?:=[\w, -]+)?|pragma: ?no (?:cover|mutate|branch)\b"
                     r"|nosec\b|NOSONAR\b|nosemgrep\b|gitleaks:allow\b|(?:checkov|tfsec|trivy|zizmor|codespell|luacheck|hadolint):? ?(?:skip|ignore)\b"
                     r"|(?:eslint|oxlint|stylelint|tslint|markdownlint|rubocop|swiftlint|yamllint|phpcs|ktlint|scalastyle|credo|jshint|jscs)[:-] ?(?:disable|ignore|off)[\w:-]*(?: [\w@/-]+)?"
                     r"|shellcheck disable=[\w,]+|yamllint disable\b|@ts-(?:ignore|expect-error|nocheck)\b|biome-ignore\b|\$FlowFixMe\b|:nocov:"
                     r"|(?:istanbul|c8|v8|coverage) ignore\b|Stryker disable\b|LCOV_EXCL_\w+|ReSharper disable\b|noinspection\b|CHECKSTYLE:? ?OFF\b"
                     r"|NOLINT(?:NEXTLINE|BEGIN)?\b|nolint\b(?::[\w,]+)?|lint:ignore\b|@(?:phpstan-ignore|psalm-suppress)[\w-]*|!no(?:check|nstrict)\b)")
CODE = re.compile(r"(?P<what>^\s*#pragma warning disable\b[\w ,]*|^\s*#pragma (?:GCC|clang) diagnostic ignored\b.*|@(?:file:)?Suppress(?:Warnings|Lint)?\(|\[(?:assembly: ?)?(?:\w+\.){0,9}SuppressMessage\("
                  r"|\[(?:\w+\.){0,9}ExcludeFromCodeCoverage\b|^\s*#!?\[(?:cfg_attr\(.*)?(?:allow|expect)\([^)]*\)|\b(?:pytest\.mark|warnings)\.(?:filterwarnings|simplefilter)\(\s*[\"']ignore)")
SKIP = re.compile(r"(?P<what>\bpytest\.(?:mark\.)?(?:skip|skipif|xfail|importorskip)\b|\bunittest\.(?:skip\w*|expectedFailure)\b|^\s*@(?:skip(?:If|Unless)?|expectedFailure)\b(?!\s*[=.])|\bself\.skipTest\("
                  r"|(?<![\w.])(?:it|test|describe|suite|context)(?:\.concurrent)?\.(?:skip|fixme|failing|todo|only)(?:\.each|If)?\b|(?<![\w.])(?:it|test|describe|suite)\(.*,\s*\{\s*(?:skip|todo)\b(?=\s*[:,}])|(?<![\w.])(?:xit|xdescribe|xtest|fit|fdescribe)\(\s*[\"'`]"
                  r"|\bthis\.skip\(|\[Ignore(?:\(|\])|\[(?:Fact|Theory|Test|TestCase)\(.*\b(?:Skip|Ignore|Explicit) ?=|^\s*@(?:Disabled|Ignore)\b|\bt\.Skip(?:f|Now)?\(|^\s*#\[(?:cfg_attr\(.*,\s*)?ignore\b)")
RUBY = re.compile(r"^\s*(?P<what>skip|pending)(?=\s+[\"'(]|\s*$|\s+(?:if|unless)\b)")
RUST = re.compile(r"\s*(?:\w+::)?\w+,?\s*(?://.*)?$")            # one lint in a list of several lines
OPENS = re.compile(r"\s*#!?\[(?:cfg_attr\(.*)?(?:allow|expect)\($")
WHEN = re.compile(r"^(?:skip|pending|this\.skip\()$|\{\s*skip$|skipif|skipunless|importorskip|^pytest\.skip$|skipTest|t\.Skip", re.I)       # only under a condition
TEST = re.compile(r"\s*(?:pub |export )?(?:async )?(?:def|class|func|function|fn)\s+\w|\s*(?:it|test|describe)\b.*[(\"'`]|\s*(?:public|internal|private) .*[({]?")
CHECK = (r"(?:(?:lint|type-?check|check|test|scan|validat|verif)(?:s|er|ing|y|e|ion)?|tsc|mypy|pyright|ruff|flake8|pylint|eslint|oxlint|biome|vitest|jest|playwright|pytest|cargo|clippy|audit|coverage|knip|vet)(?![\w./-])")
TRIGGER = re.compile(CHECK + r"|^\s*(?:on|push|pull_request|schedule):", re.I)
COMMAND = re.compile(r"(?P<what>^\s*(?:- )?continue-on-error: ?[\"']?(?:true|\$\{\{)|\ballow_failure: ?true|\bignore(?:BuildErrors|DuringBuilds): ?true|(?<!\S)--(?:no-verify|passWithNoTests|exit-zero|pass-with-no-tests)\b"
                     r"|-DskipTests\b|-Dmaven\.test\.skip\b|(?<![\w./-])" + CHECK + r".{0,300}?\|\| ?(?:true|:|exit 0|echo)(?![\w/]))", re.I)
STRICT = re.compile(r"(?<!\S)(?:-Werror\b|-D ?warnings\b|--strict\b|--max-warnings[= ]0\b|--error-on-warnings\b|--fail-on[\w-]*|--exit-code\b|--forbid-only\b)(?![\w-])")
RUNS = re.compile(r"(?:^|/)(?:\.github/|\.gitlab-ci|\.circleci/|azure-pipelines|Jenkinsfile|[Mm]akefile|[Jj]ustfile|package\.json$|next\.config|tox\.ini$|noxfile|lefthook|\.husky/|\.pre-commit|bitbucket-pipelines|\.travis|Taskfile)"
                  r"|\.(?:sh|ps1|bat|cmd)$")
PROSE = re.compile(r"\.(?:mdx?|markdown|rst|adoc|txt|csv|svg|snap|ipynb|lock|map|html?|diff|patch|po)$|(?:^|/)(?:CHANGE\w*|package-lock\.json|pnpm-lock\.yaml)$|\.min\.\w+$|(?:^|/)(?:dist|vendor|node_modules|third_party)/", re.I)
DATA = re.compile(r"(?:^|/)(?:tests?|specs?|__tests__)/(?:.*/)?(?:data|cases|corpus|samples|snapshots|input|output)/|(?:^|/)(?:testdata|__snapshots__|(?:__)?fixtures?(?:__)?)/", re.I)
TYPES = re.compile(r"\.test-d\.[cm]?tsx?$|(?:^|/)tests?\.[cm]?[jt]sx?$|(?:^|/)(?:test-d|test-dts|dtslint|type-?tests?|types?-tests?)/")
HUNK = re.compile(r"@@ -\d{1,9}(?:,(\d{1,9}))? \+(\d{1,9})(?:,(\d{1,9}))? @@")
LONG = 2000                                                      # a longer line is data or a bundle; its start is enough


def read_diff(text):
    """[(path, is a new file, [hunk])]: a hunk is a list of (sign, line number in the new file, text)."""
    files, left, right, old = [], 0, 0, None
    for raw in text.split("\n"):
        if raw[:1] not in ("", "\r", " ", "+", "-", "\\"):
            left = right = 0                                     # the counts promised more lines than came
        if left > 0 or right > 0:                                # inside a hunk a line may look like a header
            sign, body = raw[:1], raw[1:LONG].rstrip("\r")
            if sign == "\\":
                continue
            files[-1][2][-1].append((sign, at, body))
            left -= sign != "+"
            right -= sign != "-"
            at += sign != "-"
        elif raw.startswith("--- "):
            old = _name(raw[4:])
        elif raw.startswith("+++ "):
            files.append((_name(raw[4:]) or old or "", old is None, []))
        else:
            m = HUNK.match(raw)
            if m and files:
                left, right, at = int(m[1] or 1), int(m[3] or 1), int(m[2])
                files[-1][2].append([])
    return files


def _name(text):
    text = text.rstrip("\r").split("\t")[0]
    if text[:1] == text[-1:] == '"':                             # git quotes a name that is not ASCII
        text = re.sub(r"\\([0-7]{3}|.)", lambda m: chr(int(m[1], 8) & 255) if len(m[1]) > 1 else m[1], text[1:-1]).encode("latin-1", "replace").decode("utf-8", "replace")
    return None if text == "/dev/null" else re.sub(r"^[abciow]/", "", text)[:4096]


def _same(text):
    return re.sub(r"[\s\"'`]+", " ", text).strip(" ,").lower()


def _new_test(lines, at, text, added):
    """Is the test that holds this skip new as well? A mark stands above its test, a call stands inside."""
    mark, depth = text.lstrip()[:1] in "@[#", len(text) - len(text.lstrip())
    for n in range(at + 1, at + 12) if mark else range(at - 1, max(at - 200, 0), -1):
        line = lines.get(n, "")
        if TEST.match(line) and (mark or len(line) - len(line.lstrip()) < depth):
            return n in added
    return False


@functools.lru_cache(4)
def _regexes(path):
    """What to look for in a file, by its name: words in prose or test data silence nothing."""
    if PROSE.search(path) or DATA.search(path):
        return []
    return [("command", COMMAND)] * bool(RUNS.search(path)) + ([] if path.endswith(".json") else [("directive", COMMENT), ("directive", CODE), ("skipped test", SKIP)]) \
        + [("skipped test", RUBY)] * bool(path.endswith(".rb") and weight.classify(path) in ("test", "support"))


def _silences(path, text):
    """[(kind, what)] for the first words in a line that silence something."""
    for kind, regex in _regexes(path):
        for m in regex.finditer(text):
            before = re.sub(r"\\.", "", text[:m.start()])
            if kind != "command" and any(before.count(q) % 2 for q in ('"', "`", "'")):
                continue                                         # inside a string
            if regex is not COMMENT and re.search(r"(?:^|\s)(?:#|//|/?\*|<!--)", before):
                continue                                         # a comment that talks about it
            if m["what"] == "@ts-expect-error" and (weight.classify(path) in ("test", "support") or TYPES.search(path)):
                continue                                         # there it is the assertion
            return [(kind, m["what"].strip())]
    return []


def _allowed(lines):
    """The numbers of the lines that stand in a list of Rust lints which a `#[allow(` some lines above opens."""
    out, inside = set(), False
    for n, line in sorted(lines.items()):
        inside = OPENS.match(line) is not None or inside and (RUST.match(line) is not None or line.lstrip().startswith("//"))
        if inside:
            out.add(n)
    return out


def find(files, whole=lambda path: None):
    """[(kind, path, line, what, text)] for a parsed diff. whole(path): the lines of the new file, when there is one."""
    gone = Counter(_same(t) for _, _, hunks in files for h in hunks for s, _, t in h if s == "-")
    out = []
    for path, fresh, hunks in files:
        runs, lines, lints = RUNS.search(path), None, None
        test, added = weight.classify(path) == "test", {at for h in hunks for s, at, _ in h if s == "+"}
        before = Counter(what for h in hunks for s, _, t in h if s == "-" for _, what in _silences(path, t))
        for hunk in hunks:
            removed = ""
            for sign, at, text in hunk:
                if sign != "+" or not text.strip():
                    continue
                if gone[_same(text)] > 0:                        # moved or indented anew, not added
                    gone[_same(text)] -= 1
                    continue
                bare = re.sub(r"^\s*(?:#+|//+|<!--)\s?", "", text)
                if bare != text and bare.strip() and gone[_same(bare)] > 0 and (TEST.match(bare) if test else runs and TRIGGER.search(bare)):
                    out.append(("commented out", path, at, "", text))
                    continue
                words = _silences(path, text)
                if lines is None and (words or path.endswith(".rs")):
                    lines = dict(enumerate(whole(path) or (), 1)) or {n: t for h in hunks for s, n, t in h if s != "-"}
                if path.endswith(".rs") and not words and RUST.match(text):
                    removed, lints = removed or "\n".join(t for s, _, t in hunk if s == "-") or "-", lints or _allowed(lines) or {0}
                    words = [("directive", text.strip())] if at in lints and text.split(",")[0].strip() not in removed else []
                for kind, what in words:
                    if before[what] > 0:                         # the line had it before, its code changed
                        before[what] -= 1
                    elif not (WHEN.search(what) and (fresh or _new_test(lines, at, text, added))):
                        out.append((kind, path, at, what, text))
            kept = {f for s, _, t in hunk if s != "-" for f in STRICT.findall(t)} if runs else ()
            starts = {tuple(t.split()[:2]) for s, _, t in hunk if s == "+"} if runs else ()
            for sign, at, text in hunk if runs else ():
                lost = [f for f in STRICT.findall(text) if sign == "-" and f not in kept]
                if lost and tuple(text.split()[:2]) in starts:
                    out.append(("command", path, at, "without " + lost[0], text))
    return out


def changed(cwd, base):
    """The change from the merge base of `base` and HEAD to the files as they are now, new files included, and the top folder."""
    def git(*a, at=cwd):
        r = subprocess.run(["git", "-c", "core.quotepath=off", *a], cwd=at, capture_output=True)
        if r.returncode:
            raise ValueError(r.stderr.decode("utf-8", "replace").strip().split("\n")[0] or f"git {a[0]} found nothing in common between {base} and HEAD")
        return r.stdout.decode("utf-8", "replace")
    top = Path(git("rev-parse", "--show-toplevel").rstrip("\r\n"))
    start = git("merge-base", base, "HEAD").strip()
    files = read_diff(git("diff", "--no-color", "--no-ext-diff", "--no-textconv", "--src-prefix=a/", "--dst-prefix=b/", "-M", "-U0", start, "--", at=top))
    for name in git("ls-files", "-o", "--exclude-standard", "-z", at=top).split("\0"):
        data = weight.read_text(top / name) if name else None
        if data:
            files.append((name, True, [[("+", n, t[:LONG].rstrip("\r")) for n, t in enumerate(data.decode("utf-8", "replace").split("\n"), 1)]]))
    return files, top


def main(a):
    if a.patch and a.base:
        raise ValueError("give a patch, or --base REF for the change in this folder")
    if a.top < 1:
        raise ValueError("--top must be 1 or more")
    if a.patch:
        data, top = sys.stdin.buffer.read() if a.patch == "-" else Path(a.patch).read_bytes(), None
        text = data.decode("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig", "replace")
        if text.strip() and not re.search(r"^(?:@@ -\d|diff --git |Binary files )", text, re.M):
            raise ValueError("%s is not a diff" % ("the input" if a.patch == "-" else a.patch))
        files = read_diff(text)
    else:
        files, top = changed(a.dir, a.base or "HEAD")

    def whole(path):
        f = top / path if top else None
        data = weight.read_text(f) if f else None
        return data.decode("utf-8", "replace").split("\n") if data else None
    rows = find(files, whole)
    if a.json:
        print(json.dumps({"files": len(files), "quieted": [dict(zip(("kind", "path", "line", "what", "text"), r)) for r in rows]}, indent=1, ensure_ascii=False))
        return 1 if rows else 0
    for kind in sorted({r[0] for r in rows}):
        some = [r for r in rows if r[0] == kind]
        print("%s (%d)" % (kind, len(some)))
        for _, path, at, what, line in some[:a.top]:
            print("  %s:%d  %s%s" % (path, at, "[%s] " % what if what.startswith("without") else "", re.sub(r"\s+", " ", line).strip()[:160]))
        if len(some) > a.top:
            print("  and %d more (--top)" % (len(some) - a.top))
    print("%d changed files, %d places where a check was told to say less. %s" % (
        len(files), len(rows), "Repair the finding, or say in your report why it may stay." if rows else "A change can still hide a finding in ways this does not read."))
    return 1 if rows else 0
