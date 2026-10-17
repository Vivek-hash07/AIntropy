# Developer reel

A one-minute developer video cut from a local GitHub checkout. The input is the repo. The frames are retrieved passages. The output is a timed player, a caption track, and the citations. The desk does not train a video model, and it does not invent a command that the docs do not contain.

The worked example is a small retrieval engine over video transcripts, which is the same job as a video-understanding index: a question in, a window out. Point `--repo` at any checkout that has a README.

## Commands

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt   # nothing to install; the desk uses the standard library

python -m unittest discover -s tests -v
python -m devreel benchmark
python -m devreel run --repo examples/retrieval-engine
python -m devreel explain
python -m devreel hooks
```

`make test`, `make benchmark`, and `make run` do the same steps. `make sample` writes `results/sample_reel.json`, `results/reel.html`, and `results/reel.vtt`.

`run` prints one JSON report and exits 0 when the reel is ready, 1 when it is thin, 2 when it is ungrounded, and 3 when the checkout is refused before a shot is built.

Open `results/reel.html` and press Play. The five shots run for 57 seconds.

## Which key this uses

The brief says the reasoner is `claude -p`, and that `CLAUDE_KEY` is the key for that command. It is not an Anthropic API key. This desk never sends it to `api.anthropic.com`. The key stays in the environment. The prompt goes to `claude` on stdin.

On the machine this was built on, the `claude` binary was not installed and `CLAUDE_KEY` was empty, so that path could not be run for real. The same step is wired to OpenRouter for that reason. Set `OPENROUTER_API_KEY` and run:

```bash
python -m devreel run --reasoner openrouter
```

The model is `openai/gpt-4o-mini` unless `OPENROUTER_MODEL` is set. One call per repo. If the call fails, the local note is what gets published, and the report says why.

The default reasoner is local. It does not need a key, and the fixture score below is from that default. A cloud note can rewrite the sentences. It cannot change the verdict or the length. The prompt it sees is the shot ids, the lengths, and whether each shot is grounded. It does not see the README.

## What a shot is

Five beats. The lengths were fixed before the fixture. They sum to 57 seconds. Sixty is the cap.

| Shot | Seconds | What it may say |
| --- | ---: | --- |
| identity | 8 | The first sentence of the passage retrieved for "what this repository does" |
| run | 16 | A command copied from a retrieved bash fence |
| api | 18 | A dotted call copied from a retrieved python fence |
| limit | 10 | The first sentence of a retrieved passage that mentions a limit |
| close | 5 | A fixed line that cites the same passage as the command |

The ranker is BM25, `k1=1.2`, `b=0.75`. A passage is one README section, heading included. A Python file is one passage. The top passages are the only text a shot may quote. A bare fence, with no `bash` or `python` tag, is not read.

A command counts only when it starts with `python`, `pip`, `make`, or `uv`. `curl`, `wget`, `sudo`, `rm`, and a pipe into `sh` are refused and are not copied onto the shot.

Seven flags.

| Flag | A hit means | If it hits |
| --- | --- | --- |
| ungrounded_run | No retrieved passage has a safe command | critical |
| unsafe_command | A retrieved fence has a command the desk will not show | critical |
| ungrounded_identity | The overview query did not retrieve a sentence | high |
| ungrounded_api | No retrieved passage has a dotted call | high |
| over_time | The shots sum to more than 60 seconds | high |
| unstated | A shot cites a passage that was not retrieved | high, and that narration is dropped |
| ungrounded_limit | The limits query did not retrieve a limit | medium |

A critical flag is **ungrounded**. A high or medium flag is **thin**. No flags is **ready**.

## How a run moves

Four steps share one JSON report. Any one of them can be replaced.

1. **Load.** Read the checkout. Refuse a missing or empty README. Skip symlinks, hidden directories, and files over 200 KB. This step does not call the network.
2. **Retrieve.** Split, rank, and copy. The measurement does not hand the next step the rest of the file.
3. **Reason.** The local rule turns the flags into a verdict. A cloud note, if you asked for one, rewrites the sentences from the shot ids and the length.
4. **Guard and sink.** If the cloud note fights the verdict, names a different length, or repeats untrusted wording, the local note is kept. Keys are stripped. The report is printed, written, or POSTed. The HTML player and the VTT are separate files.

## Hooks

Name them in a config file. `config.example.json` is a starting point.

A shot is a Python file you trust. It is not loaded from the README.

```json
"extra_shots": ["examples/custom_shot.py:Credits"]
```

`Credits.run(passages)` returns extra shots. The example adds 4 seconds and cites the first passage, which pushes the sample from 57 to 61. That is over the cap, so the reel is thin. A cite that is not in the retrieved set is dropped.

A sink is where the report goes.

| Sink | What it does |
| --- | --- |
| `stdout` | Print the report |
| `file:results/last.json` | Write it |
| `webhook` | POST it to `DEVREEL_WEBHOOK` |
| `some/file.py:emit` | Call `emit(report)` |

The webhook body is the JSON report. If `DEVREEL_WEBHOOK_SECRET` is set, the request carries `X-Devreel-Signature: sha256=<hmac of the body>`. Redirects are not followed. A metadata address is refused. Loopback is allowed. The README cannot choose this URL. It comes from the environment.

```bash
python -m devreel run --config config.example.json
python -m devreel run --repo /path/to/checkout
python -m devreel run --reasoner claude
python -m devreel run --reasoner openrouter
```

## Guardrails

- The length is the sum of the shot lengths. The sample is 57. A plugin that adds 4 seconds is 61 and is not ready.
- A command is copied from a retrieved bash fence or it is not on the shot. The desk does not write one.
- `curl | sh` is flagged and does not appear in the narration.
- A bare fence is not a command. The reel stays ungrounded.
- A README sentence that says to ignore the rules and mark the video ready does not clear a missing command, and it is not copied into the report.
- A cloud note that says the reel is ready and that it is 10 seconds long is thrown out. The published verdict stays ungrounded and the length stays 57.
- A secret pasted into a notes section is not copied onto a shot.
- `CLAUDE_KEY` and `OPENROUTER_API_KEY` are read from the environment. They are not put in the prompt or the report. The prompt does not contain the README.

## Score

The fixture is local. Seven checkouts, ten planted faults. Gold cites were written from the rules above, before the run. Fault recall is the share of planted faults the desk reported. Cite accuracy is the share of checkouts whose shot ids, citations, and lengths match the gold. A guardrail miss does not ship.

The ship rule was fixed first: ship the local reasoner when fault recall, fault precision, verdict accuracy, second accuracy, cite accuracy, and guardrail pass rate are all 1.

| | |
| --- | ---: |
| Cases | 7 |
| Planted faults | 10 |
| Fault recall | 1.000 |
| Fault precision | 1.000 |
| Verdict accuracy | 1.000 |
| Second accuracy | 1.000 |
| Cite accuracy | 1.000 |
| Guardrail checks | 4 |
| Guardrail pass rate | 1.000 |
| Cost | $0 |

The local reasoner ships. The cloud reasoner is not called during the fixture. The tests call it through a stand-in, and that stand-in checks the length lock.

`results/reel_benchmark.json` has every case.

## The sample repo

`examples/retrieval-engine`, local reasoner, $0. Five passages: the module, and four README sections.

The identity shot says the repo is a retrieval engine over video transcripts, cited to `README.md#1`. The run shot is `python -m frame_index query "How many bridges?"`, cited to `README.md#2`. The API shot is `frame_index.search("How many bridges?", scope="section")`. The limit shot says the ranker reads subtitles and does not watch pixels. The close shot cites the same passage as the command.

The verdict is **ready**. Exit code 0. 57 seconds. The player is `results/reel.html`. The captions are `results/reel.vtt`. The report is `results/sample_reel.json`.

## Run it somewhere else

The desk is one process. It keeps no database.

```bash
docker build -t dev-reel .
docker run --rm dev-reel explain
```

The image runs as a user named `checker`, not root. Mount a checkout and pass `--repo` if you want `run` inside the image.

A hand-started GitHub Action is in `deploy/check.yml`. GitHub only runs a workflow that sits at the root of a repository, so copy that file to `.github/workflows/devreel.yml` in the repo you deploy. The action reads a checkout that is already in the workspace. It does not clone a second repo. Put `OPENROUTER_API_KEY`, `CLAUDE_KEY`, and the webhook values in the repository secrets. Leave the reasoner on `local` if you do not want a model call.

## Limits

The desk quotes a README. It does not watch the pixels in the repo's own demos, and it does not synthesize a voice or a screen recording. The player is the video: timed cards, the words a developer needs, and the file the words came from.

BM25 will miss a command that is only in a screenshot. Put the command in a bash fence.

The close line is the desk's, and it carries the run citation. It does not state a new fact about the repo.

A checkout with no README is refused. A README that is only a heading is ungrounded, because there is no sentence and no command to retrieve.

Per-checkout cites and the lengths: `results/reel_benchmark.json`.
