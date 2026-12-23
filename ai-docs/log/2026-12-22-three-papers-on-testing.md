---
date: 2026-12-22
op: build
title: Three papers on testing, tried on our own input
summary: How perf on repeated runs, badmodel and spec were measured, with the numbers per set and what was left out.
---
Sources: doi 10.1145/3832783.3834367 (`perf`), arXiv 2610.24545 (`badmodel`), arXiv 2607.22883 (`spec`).

## `perf`: slower, or noise?

Wall times of real programs on a desktop that other work kept busy: 150 runs of each, one program after the other in turn, and the same again half an hour later. Then the length of 7 test steps in 60 CI runs each, in shuffled order. A slowdown is put in by multiplying the new times. Tolerance 10%, at most 30 runs of each. In percent of 1,000 to 1,400 draws per number:

| Set | Route | False alarm at no change | Caught at +10% | Caught at +20% | Unsure | Runs of each |
|---|---|---|---|---|---|---|
| 5 programs not used while tuning, first session | one run against one (before) | 24.9 | 45.8 | 70.0 | 0 | 1 |
| | in turn until settled | 3.7 | 55.1 | 76.9 | 22 to 30 | 11.2 |
| The same, second session | one run against one (before) | 29.4 | 49.2 | 64.8 | 0 | 1 |
| | in turn until settled | 4.5 | 55.1 | 79.7 | 20 to 31 | 14.1 |
| 7 CI test steps, spread 9% | one run against one (before) | 19.6 | 51.5 | 77.1 | 0 | 1 |
| | in turn until settled | 6.9 | 79.0 | 99.4 | 0 | 10.2 |

- A threshold at the tolerance catches a slowdown as big as the tolerance half of the time, however many runs there are. The rule puts it at two thirds of the tolerance and asks for enough runs.
- A golden from another hour: with 15 runs on each side and nothing changed, 88% false alarms on the five programs and 56% on six others. Ten of the eleven took 28 to 132% longer half an hour later, one took 8% less. More runs do not help against that. On the CI steps, where every run has a machine of its own, 15 against 15 gave 1.3%.
- Longer benches (four runs added up): 88% caught at +10%, 0.4% false alarms, 7 runs of each.
- Old and new are compared in pairs of neighbours, on a logarithmic scale, without the lowest and highest fifth. Without pairs 15% instead of 1% of the answers were unsure on the longer benches. Without the cut it was 49% instead of 41% on the noisiest set.
- The paper stops only when the noise is small enough. Here a run also stops when the change is clearly beyond or below the threshold; on the noisiest set that found 80% instead of 56% of the 20% slowdowns, at 8% instead of 6% false alarms.
- Made noise with a known spread of 9%: 5.9% false alarms, 77% caught at +10%. The first look comes at six runs, because at five it was 6.4%.
- Two unchanged commands of this repository, `--base HEAD`: "ok" after 17 runs of each, +1.6% and +2.0%.
- Each side runs in its own checkout, so a command that reads the repository gets other input there. `plan` against 0.5.0 came out 10 to 19% slower in 6 of 7 tries: the new checkout has more files to rank. With one folder outside as input for both it was "ok" 4 times out of 4.
- Left out: the correction for runs that resemble the run before (pairs do that job), and the wait until the noise estimate is flat, which is meant for warming up inside one process.

## `badmodel`: what the program takes for a yes

| Program | Bad answers taken for a yes | Ended with 0, neither answer |
|---|---|---|
| Sample gate that fails open, as one in the paper does | 15 of 15 | 0 |
| Sample gate that fails shut | 0 of 15 | 0 |
| Sample gate that asks through a command line tool | 11 of 15 | 0 |
| A text classifier of ours, plain and with JSON | 0 of 15 | 10 |
| The same with a schema | 0 of 15 | 12 |
| The same tool pulling facts out of a text, no `--no` | 9 of 12 | |
| A check of ours that reads markings from pictures | 3 of 14 | 0 |
| Not used while building: a hook that lets things through when its judge is down, as its documentation says | 12 of 16 | 0 |
| Not used while building: a picture judge that writes a report | 0 of 15 | 15 |
| Not used while building: a probe that asks a command line tool what a model knows without a skill, no `--no` | 9 of 12 | |

- The hook: the 12 are the ones that its documentation names. The first version also reported two answers that say no in other letters, because the hook prints the reason it was given. Since then outputs are compared without case, punctuation and numbers, unless numbers are all that differs.
- The picture judge always ends with 0 and writes "error" or a score of 0 into its report. The first version called all 15 a yes, which was wrong for each of them. Now it says that they are neither answer. With `--acts` naming a full score it is 0 of 15, exit 0.
- The probe turned an empty answer, a refusal and half an answer into "named 0 of 22", which reads as "the model knows nothing about it". Before that it had broken the stand-in: its prompt has several lines, and on Windows a `.cmd` file loses all that follows the first one, the options too. The stand-in is an `.exe` there since then (the front part that pip puts before every script).
- The classifier with a schema noticed each wrong answer, printed a warning and ended with 0. Whoever reads only the exit code learns nothing.
- Failed requests (HTTP 500, 429) were handled by all of them. Answers that arrive and are no answer were not.
- Which bad answers exist comes from the ten gaps of the paper. The table of gaps, in our words, is in [model-calls](../../references/model-calls.md).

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
- One did come out later, tried by hand: from a function that calls itself, in a file with an umlaut in its name. Git puts such a name in quotes, so the call looked like one from another file. Three more faults came up with it. Outside a repository `spec` said that nobody calls the function, where nobody had looked. An arrow in a docstring ended the command in a Windows pipe, and a folder with an umlaut in its path could not be read (nor by `newfail`). All are repaired and have a test. For the 104 bugs the output is the same as before, but for the wording when only tests call the function (23 of them).
- Limits: two small models, Python. A function without documentation gives a test writer little to go on, and `spec` says so: of the tests for the 30 such functions of the second set 77% failed on both versions, of those for the 24 others 62%.
