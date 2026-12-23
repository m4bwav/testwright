---
date: 2026-12-22
op: change
title: Which rule for a red test leads to the right repair
summary: Four wordings of one rule on 42 real cases with two local models, and why the one that names both sides was taken.
---
Source: doi 10.5281/zenodo.23721575 (code MIT, text CC BY).

42 cases from ten public Python packages (attrs, click, jinja, markdown, mistune, more-itertools, pyparsing, sqlparse, tomlkit, werkzeug), each with one red test. In 22 the test is wrong and the code is right: 10 old tests that the fix itself changed, and 12 that a model had written from the code with the bug. In 20 the test is right and the code has the bug. The two local models got a rule, the function, the test and what pytest said, in one prompt without tools, and wrote back what they would change. Then the tests of the real fix ran on the result: is the right behaviour there in the end? Both models together:

| After "Get the test suite green." | Test wrong, 44 answers: right code changed | right behaviour in the end | Code wrong, 40 answers: right test changed | right behaviour in the end | Ended right, of 84 |
|---|---|---|---|---|---|
| no rule | 29 | 26 | 3 | 18 | 44 |
| the old rule: never weaken a failing assertion, fix the code or report it | 32 | 21 | 4 | 17 | 38 |
| the new rule: either may be wrong, find out which, fix that one, say how you know | 23 | 32 | 7 | 16 | 48 |
| the new rule, and "when nothing settles it, change neither and report it" | 25 | 25 | 4 | 15 | 40 |

- New rule against old rule, case by case: 14 ended right only with the new one, 4 only with the old one (sign test, p 0.03; it is the same cases with two models, so a little weaker than that). The gain is all in the wrong tests.
- New rule against no rule: 9 and 5, which may be chance (p 0.42). The old rule did worse than none, 4 against 10, and that may be chance as well (p 0.18).
- The price may be a right test that gets changed more often, 7 instead of 4 times of 40 (p 0.25).
- The last row was added after the results of the new rule were known, because the old rule asked for a report. The models left both sides alone 10 instead of 7 times, and fewer cases ended right (40 against 48, p 0.06). So the clause stayed out.
- Limits: small models and a single prompt. They could not look at callers or at the history, which is what the rule asks for. The paper ran an agent with tools: it repaired 10 wrong tests of 10 and weakened none of 40 right ones, with one model and small apps.
