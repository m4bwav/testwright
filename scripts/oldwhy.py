"""testwright oldfail: which files are the test, and did the old code fail for a reason that says something.

A test that needs a function the fix added stops at that name on the old code, whatever it checks: `assert True` below such an
import fails there too. The same goes for a test file that is taken away together with the fix. So the tests stay as they are on
both sides, and a failure that is nothing but a name the fix brought in proves nothing. n8n asks this of every bug fix: the first
run must fail with the bug from the report, not with an import error.
"""
# harvestwright: n8n-io-n8n https://github.com/n8n-io/n8n tier - 2026-12-23 (idea from its unit-testing and fault-harness rules; own code)
import os
import re

import weight

LONG = 500                                                      # a longer line is data; its start names the error
NAMES = re.compile(r"cannot import name '(\w+)'|No module named '([\w.]+)'|has no attribute '(\w+)'|unexpected keyword argument '(\w+)'|\bname '(\w+)' is not defined"
                   r"|\b(\w+)\)? is not a (?:function|constructor)\b|\b(\w+) is not defined|does not provide an export named '(\w+)'|Cannot find (?:module|package) '([^']+)'"
                   r"|has no exported member '?(\w+)|Property '(\w+)' does not exist|does not contain a definition for '(\w+)'|The (?:type or namespace )?name '(\w+)' (?:does not exist|could not be found)"
                   r"|\bundefined: (?:\w+\.)?(\w+)|has no field or method (\w+)|cannot find [\w ,]{1,40} `(\w+)`|\bno [\w ]{1,40} named `(\w+)`|unresolved import `([\w:]+)`")
STATES = re.compile(r"\s*(?:E\s+)?(?:Uncaught |Unhandled )?(?:[\w.]{0,120}?(?:Error|Exception|Exit|Failed|Failure|Interrupt|Warning)\b(?: \[\w+\])?(?::|\s*$)|E\s+assert\b)"
                    r"|.{0,300}?\berror(?:\[\w+\]| \w+\d+)?: |\s*not ok\b|.{0,200}\bpanicked at\b")


def tests(old, root, cwd, cmd):
    """The files that stay as they are: tests and what they use. old: {path: bytes at REF, or None when it is new}."""
    words = [w.split("::")[0] for w in re.split(r"[\s\"'=]+", cmd.replace("\\", "/")) if w]
    named = {os.path.normcase(os.path.abspath(cwd / w)) for w in words if len(w) < 1000 and "\0" not in w}
    kept = [fp for fp, data in old.items() if weight.classify(fp.relative_to(root).as_posix()) in ("test", "support")
            or data is None and os.path.normcase(str(fp)) in named]      # the command cannot run a file that is not there
    if len(kept) < len(old):
        return kept
    if all(old[fp] is None for fp in kept):
        raise ValueError("the old version has none of these files, so any test fails there: name the files of the fix, not the test")
    return []                                                    # the fix is in the test itself


def missing(out, new, old):
    """The names that the fix brought in, when the old code failed for want of them and for nothing else."""
    def words(versions):
        return set(re.findall(r"\w+", " ".join(data.decode("utf-8", "replace") for data in versions.values() if data)))
    brought, found = words(new) - words(old), []
    for fp, data in old.items():
        if data is None and new[fp] is not None:
            brought.add(fp.parent.name if fp.stem in ("__init__", "index", "mod") else fp.stem)
    for line in out.splitlines():
        line = line[:LONG]
        names = [re.split(r"[./:\\]+", re.sub(r"\.[cm]?[jt]sx?$", "", n))[-1] for m in NAMES.finditer(line) for n in m.groups() if n]
        if any(n in brought for n in names):
            found += [n for n in names if n in brought and n not in found]
        elif STATES.match(line) and "test module" not in line:   # a runner's own line above the real one
            return []
    return found
