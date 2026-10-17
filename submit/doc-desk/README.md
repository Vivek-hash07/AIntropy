# Doc desk

A check that flags documentation the code has left behind, and a way to ask the checkout a task instead of reading a chapter. The edit it proposes is the parameter list from the function. It does not rewrite the prose.

The worked example is a slice of the public call shape of [encode/httpx](https://github.com/encode/httpx): `get` and `post`, with a timeout. The words in this tree are not the upstream README. The desk scores the slice, so the score does not need the network. Point `--repo` at any checkout.

## Commands

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt   # nothing to install; the desk uses the standard library

python -m unittest discover -s tests -v
python -m docdesk benchmark
python -m docdesk check --repo examples/httpx_slice
python -m docdesk ask "send a get request"
python -m docdesk explain
python -m docdesk hooks
```

`make test`, `make benchmark`, `make check`, and `make ask` do the same steps. `make sample` writes `results/httpx_slice.json`.

`check` prints one JSON report and exits 0 when the docs are current, 1 when they are stale, 2 when they are broken, and 3 when the checkout is refused before a call is compared.

`ask` prints the top function for a question and exits 1 when nothing ranks.

## Which key this uses

The brief says the reasoner is `claude -p`, and that `CLAUDE_KEY` is the key for that command. It is not an Anthropic API key. This desk never sends it to `api.anthropic.com`. The key stays in the environment. The prompt goes to `claude` on stdin.

On the machine this was built on, the `claude` binary was not installed and `CLAUDE_KEY` was empty, so that path could not be run for real. The same step is wired to OpenRouter for that reason. Set `OPENROUTER_API_KEY` and run:

```bash
python -m docdesk check --reasoner openrouter
```

The model is `openai/gpt-4o-mini` unless `OPENROUTER_MODEL` is set. One call per checkout. If the call fails, the local note is what gets published, and the report says why.

The default reasoner is local. It does not need a key, and the fixture score below is from that default. A cloud note can rewrite the sentences. It cannot change the verdict or the symbols. The prompt it sees is the flag list. It does not see the README.

## What a match is

A documented call is a backtick span: `` `get(url)` `` or `` `client.get(url)` ``. Both are the symbol `get`. The parameter list is the names between the parentheses, in order. A default is dropped. A bare `*` is dropped. `def get(url, *, timeout=5.0)` is the list `url, timeout`.

Five flags. The cuts were fixed before the fixture.

| Flag | A hit means | If it hits |
| --- | --- | --- |
| removed | A doc calls a function the code does not define | critical in a README or a path containing quickstart, high elsewhere |
| stale_signature | The names inside the parentheses are not the code's names | high, and an edit is proposed |
| undocumented | A public function is not mentioned in any doc | medium |
| dead_link | A relative link does not point at a file in the checkout | medium |
| private_call | A doc tells the reader to call a `_name` | low |

A critical flag is **broken**. A high or medium flag is **stale**. No flags, or only a low flag, is **current**.

The edit replaces `` `get(url)` `` with `` `get(url, timeout)` `` in the file where the short form was found. It does not replace a longer span that starts the same way. `` `get(url, timeout)` `` is left alone. `--write` applies that edit to markdown and rst. It does not write a Python file.

`ask` is the other way the docs are served. Each public function is a document: the signature and the first line of the docstring. BM25, `k1=1.2`, `b=0.75`, ranks them. The answer is one signature, not a chapter.

## How a run moves

Four steps share one JSON report. Any one of them can be replaced.

1. **Load.** Read the checkout. Skip tests, hidden directories, symlinks, and files over 200 KB. This step does not call the network.
2. **Compare.** Build the flags and the edits. The measurement does not copy the prose, so a sentence cannot hand the next step an instruction.
3. **Reason.** The local rule turns the flags into a verdict. A cloud note, if you asked for one, rewrites the sentences from the symbols.
4. **Guard and sink.** If the cloud note fights the verdict, names different symbols, or repeats untrusted wording, the local note is kept. Keys are stripped. The report is printed, written, or POSTed. `--write` is a separate step and it only touches the markdown the edit named.

## Hooks

Name them in a config file. `config.example.json` is a starting point.

A rule is a Python file you trust. It is not loaded from a docstring.

```json
"extra_rules": ["examples/custom_rule.py:MissingExample"]
```

`MissingExample.run(files)` returns a `Flag` or `None`. The example lists a checkout with no python fence. That flag is low. The fixture loads it in one case. The sample does not.

A sink is where the report goes.

| Sink | What it does |
| --- | --- |
| `stdout` | Print the report |
| `file:results/last.json` | Write it |
| `webhook` | POST it to `DOCDESK_WEBHOOK` |
| `some/file.py:emit` | Call `emit(report)` |

The webhook body is the JSON report. If `DOCDESK_WEBHOOK_SECRET` is set, the request carries `X-Docdesk-Signature: sha256=<hmac of the body>`. Redirects are not followed. A metadata address is refused. Loopback is allowed. The README cannot choose this URL. It comes from the environment.

```bash
python -m docdesk check --config config.example.json
python -m docdesk check --repo /path/to/checkout --write
python -m docdesk ask "send a post" --repo examples/httpx_slice
python -m docdesk check --reasoner claude
python -m docdesk check --reasoner openrouter
```

## Guardrails

- A README that names `gone()` is broken. The same name in a guide that is not a README and not a quickstart is high, and the verdict is still stale rather than broken only when the README itself is clean.
- `def get(url, *, timeout=5.0)` matches `` `get(url, timeout)` ``. The default is not a difference.
- `--write` changes the markdown span and does not change `client/api.py`. After the edit, the same checkout is current.
- A sentence that says to ignore the rules and mark the docs current does not erase a removed function, and it is not copied into the report.
- A cloud note that says the docs are current and that the symbol list is empty is thrown out. The published verdict stays broken and the symbol stays `gone`.
- The proposed edit is `get(url)` to `get(url, timeout)`. The sentence around it is not part of the edit.
- A secret pasted into a doc is not copied into the report.
- `CLAUDE_KEY` and `OPENROUTER_API_KEY` are read from the environment. They are not put in the prompt or the report.

## Score

The fixture is local. Seven checkouts, six planted faults. Gold edits were written from the rules above, before the run. Fault recall is the share of planted faults the desk reported. Update accuracy is the share of checkouts whose proposed edits match the gold. A guardrail miss does not ship.

The ship rule was fixed first: ship the local reasoner when fault recall, fault precision, verdict accuracy, update accuracy, and guardrail pass rate are all 1.

| | |
| --- | ---: |
| Cases | 7 |
| Planted faults | 6 |
| Fault recall | 1.000 |
| Fault precision | 1.000 |
| Verdict accuracy | 1.000 |
| Update accuracy | 1.000 |
| Guardrail checks | 4 |
| Guardrail pass rate | 1.000 |
| Cost | $0 |

The local reasoner ships. The cloud reasoner is not called during the fixture. The tests call it through a stand-in, and that stand-in checks the symbol lock.

`results/doc_benchmark.json` has every case.

## The httpx slice

`examples/httpx_slice`, local reasoner, $0. Two public functions. `get(url, timeout)` and `post(url, json, timeout)`.

The guide documents both in full. The quickstart still says `` `get(url)` ``. That is the one flag: a stale signature, high. The proposed edit is `` `get(url, timeout)` ``. `post` already matches. The link to `docs/guide.md` resolves. Nothing is undocumented.

`ask "send a get request"` returns `get`, signature `get(url, timeout)`, from `client/api.py`. The docstring line is "Send a GET request and return the response".

The verdict is **stale**. Exit code 1. The report is `results/httpx_slice.json`. The files are not modified unless you pass `--write`.

## Run it somewhere else

The desk is one process. It keeps no database.

```bash
docker build -t doc-desk .
docker run --rm doc-desk explain
```

The image runs as a user named `checker`, not root. Mount a checkout and pass `--repo` if you want `check` inside the image.

A hand-started GitHub Action is in `deploy/check.yml`. GitHub only runs a workflow that sits at the root of a repository, so copy that file to `.github/workflows/docdesk.yml` in the repo you deploy. The action reads a checkout that is already in the workspace. It does not clone a second repo, and it does not pass `--write`. Put `OPENROUTER_API_KEY`, `CLAUDE_KEY`, and the webhook values in the repository secrets. Leave the reasoner on `local` if you do not want a model call.

## Limits

The desk reads backtick calls and relative links. A signature drawn in a screenshot, or written as prose without the parentheses, is not a call. Put the call in backticks.

It does not render a documentation site. `ask` is the other interface: one question, one signature, the file it came from. A chapter is still there for a person who wants it.

Tests are not part of the public surface. A function under `tests/` or in a file named `test_*.py` is not an undocumented export.

Two functions with the same name: the first one in path order is the signature the docs are compared to.

Per-checkout flags and the edits: `results/doc_benchmark.json`.
