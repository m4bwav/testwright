---
date: 2026-12-22
op: build
title: Three papers on testing, tried on our own input
summary: How perf on repeated runs, badmodel and spec were measured, with the numbers per set and what was left out.
---
Sources: doi 10.1145/3832783.3834367 (`perf`), arXiv 2610.24545 (`badmodel`), arXiv 2607.22883 (`spec`).

## `spec`: tests written from the code copy its bugs

50 bugs in ten Python packages (attrs, click, jinja, markdown, mistune, more-itertools, pyparsing, sqlparse, tomlkit, werkzeug, five each), all with a fix that changed one public function. Two local models (gemma4:12b, qwen3-coder:30b) wrote tests for the version before the fix. Each test then ran on the code before and after it. A test that passes before and fails after asserts the bug, one that does the opposite catches it. Both models together:

| What the model had | Tests | Assert the bug | Catch the bug | Fail on both versions | Bugs asserted, of 100 | Bugs caught, of 100 |
|---|---|---|---|---|---|---|
| the code | 650 | 20 (3.1%) | 8 (1.2%) | 54% | 9 | 6 |
| what `spec` prints | 703 | 3 (0.4%) | 13 (1.8%) | 64% | 2 | 9 |
| a description it wrote from the code, without the code | 667 | 8 (1.2%) | 13 (1.9%) | 54% | 4 | 7 |
| the same, written after it had looked for faults | 632 | 3 (0.5%) | 9 (1.4%) | 61% | 2 | 8 |
| the code, after it had looked for faults | 650 | 12 (1.8%) | 8 (1.2%) | 46% | 7 | 8 |
| the code and the description | 613 | 16 (2.6%) | 11 (1.8%) | 47% | 6 | 9 |

The first and the second row again, on 54 bugs that nobody had looked at until then: the rest of the 104 that were collected, four of them from repositories of ours.

| What the model had | Tests | Assert the bug | Catch the bug | Fail on both versions | Bugs asserted, of 108 | Bugs caught, of 108 |
|---|---|---|---|---|---|---|
| the code | 710 | 18 (2.5%) | 14 (2.0%) | 50% | 10 | 9 |
| what `spec` prints | 723 | 2 (0.3%) | 8 (1.1%) | 70% | 2 | 8 |

- Bug by bug, both sets together: 18 were asserted only with the code in view, 3 only without it (sign test, p 0.001; it is the same 104 bugs with two models, so a little weaker than that).
- It does not catch more bugs. The first set looked like it (9 against 6), the second did not (8 against 9).
- The paper measured 3.8% and 3.0% with the code in view, in Java, with 11 models. It also found that a description next to the code helps little: the code has to go. The last two rows say the same.
- The paper lets a model write the description, in two rounds. What people already wrote (names, types, documentation, class, callers) did as well here and needs no model.
- The price: without the code more tests are simply wrong. 64% instead of 54% failed on both versions in the first set, 70% instead of 50% in the second. That kind is red on the day it is written, and one look settles it. A test that asserts a bug is green for years.
- Does it print code by mistake? It was run on each function of nine Python packages, of this repository, of a JavaScript and a TypeScript project and of a C# game, 11,642 in all. 10,478 were found; nearly all the rest sit inside another function or were calls that the plain search took for functions. Then on 14 open source projects in twelve languages (JavaScript, TypeScript, Java, Kotlin, Scala, Swift, Dart, Go, Rust, PHP, C, C++): 6,882 of 7,104 found, and what was missed there are mostly C++ macros and constructor lists and Dart parameters of a function type. No line of a body came out, and nothing crashed.
- Limits: two small models, Python. A function without documentation gives a test writer little to go on, and `spec` says so: of the tests for the 30 such functions of the second set 77% failed on both versions, of those for the 24 others 62%.
