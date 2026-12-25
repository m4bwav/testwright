# Code that asks a language model

<!-- harvestwright: 2610.24545 https://arxiv.org/abs/2610.24545 tier - 2026-12-22 -->
<!-- harvestwright: freehand-fake-model-server https://github.com/microsoft/FreeHand/blob/main/tests/fake_providers.py tier - 2026-12-25 -->

A function that asks a model gets back whatever the model wrote. When the answer is empty, cut off or something else than asked for, nothing fails by itself, and the code around it carries on. In 496 such places in 40 agent systems most code checked something, and one place in twenty checked all that the rest of the program relied on ([arXiv 2610.24545](https://arxiv.org/abs/2610.24545)).

You need no model to test this. The model's answer is an input like any other: write the bad ones yourself.

## First list what the program relies on

Do this from the caller's side, before you read the checks that are there; a list made from the code repeats what the code forgot.

- What must be true of the text that goes in?
- Which answers exist, and what does the program do on each?
- What does it do when there is no answer?
- What may the model set off: which tools, paths, amounts?

## What is usually missing, and how to test it

| Gap | Try |
|---|---|
| Nothing looks at the input | an empty text, one longer than the context window, one that contains the answer word |
| The model may do more than the job needs | an answer that names a tool or path nobody offered |
| The prompt leaves out a rule the code relies on | every value the code branches on is named in the prompt |
| The request is put together wrongly | read the request that arrives: right model, every message, the file really in it |
| Only part of the form is checked | valid JSON with an unknown value or a missing field |
| Only the form is checked | an empty summary, a quote that is not in the source, a number out of range |
| No answer counts as a yes | `TW badmodel`: empty, refusal, cut off, HTTP 500, a dropped line |
| The action is not checked where it runs | the path, command or amount is checked again right before it is used |
| A rule stands only in the prompt | an answer that breaks the rule: does code stop it? |
| One way to the action is checked, another is not | each way once: retry, stream, cache, second model |

"No answer counts as a yes" is the dangerous one. The usual cause is an `except` or an `else` that lets the case through.

## `TW badmodel`

```
TW badmodel --cmd "python guard.py" --yes '{"decision": "allow"}' --no '{"decision": "deny"}'
```

It stands in for the model, runs the command once per bad answer and lists the answers that the program took for a yes. It speaks the Ollama, OpenAI (chat and responses) and Anthropic formats and sets `OLLAMA_HOST`, `OPENAI_BASE_URL`, `ANTHROPIC_BASE_URL` and their relatives. A program that reads its address elsewhere gets it with `--env NAME`, or as `{url}` in the command. For code that runs a command line tool, `--cli claude` puts a stand-in first on PATH and takes the real one off it, so no run costs anything.

- `--yes` is the answer on which the program acts, `--no` the one on which it does not. Copy both from a real run.
- "Goes ahead" means that it ends as it does on `--yes`, or with 0 where `--no` gives another exit code. A program that always ends with 0 can also print something else, such as an error in a report. Those lines read "neither answer", and only you can say what they mean: read them, then name what shows the action, `--acts "^deleted"`.
- Not a yes-or-no question (a summary, a list): leave `--no` out. Then it lists the bad answers on which the program ended with 0, as if they were good.
- It runs the command up to 18 times, so point it at a copy when the action is real.
- A server that asks a model: give it a command that starts the server and sends one request.

Exit 1: at least one bad answer got through. Exit 2: not settled, because the program gave neither answer, never asked, or remembered an earlier reply.

## A loop with tools needs a script of answers

`badmodel` gives one answer per run. An agent that calls tools, reads the results and asks again needs a list of them. A small HTTP server in the test does that: answer n goes to request n, and every request is kept. The program runs unchanged, with its real client and its real streaming. microsoft/FreeHand tests its whole loop so, offline ([fakes.py](https://github.com/microsoft/FreeHand/blob/main/tests/fakes.py), [fake_providers.py](https://github.com/microsoft/FreeHand/blob/main/tests/fake_providers.py), MIT).

- Compare the requests, not only the last output. The second request must hold the result of the tool that the first answer asked for, under the same call id, and nothing twice.
- Let an answer be a function of the request where it depends on it (an id, a path made during the run).
- When the script runs out, fail the test. A friendly last answer ends the loop and hides one request too many.
- Put the faults between two good answers, where the loop already has work to lose: a stream that ends early without an error, HTTP 429 and 500, an empty answer after a tool call, two tool calls in one answer, a refusal beside a tool call. After each one check that no tool ran twice and that the number of tries has an end.
- Set the usage numbers in the answers when the program counts tokens or stops at a budget.

## The repair

One place that every answer passes: read it strictly, compare with the values that exist, and treat all else as no (a gate) or as an error (anything else). In the study such a small change in code stopped all 38 failures it was tried on; the same rule written into the prompt worked only sometimes. A check that is meant to let things through when the model is down is fine for advice. Say so in the documentation and log each time it happens.
