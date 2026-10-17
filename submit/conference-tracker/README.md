# Conference desk

A check on a calendar of conferences, talk deadlines, and sponsorships. It fills the form fields the company has already written down, and it sends one notice when a deadline or a blank field needs a person. The sheet decides the dates. A note can explain them. It cannot move them.

The shape is a company profile and a CSV of events. An alert hook is where a later CFP feed would sit. The desk does not call a conference site.

## Commands

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt   # nothing to install; the desk uses the standard library

python -m unittest discover -s tests -v
python -m confdesk benchmark
python -m confdesk run --as-of 2026-10-17
python -m confdesk explain
python -m confdesk hooks
```

`make test`, `make benchmark`, and `make run` do the same steps. `make sample` writes `results/sample_calendar.json`.

`run` prints one JSON report and exits 0 when the calendar is on track, 1 when something is due, 2 when a watched deadline has already passed, and 3 when the files are refused before a date is scored.

## Which key this uses

The brief says the reasoner is `claude -p`, and that `CLAUDE_KEY` is the key for that command. It is not an Anthropic API key. This desk never sends it to `api.anthropic.com`. The key stays in the environment. The prompt goes to `claude` on stdin.

On the machine this was built on, the `claude` binary was not installed and `CLAUDE_KEY` was empty, so that path could not be run for real. The same step is wired to OpenRouter for that reason. Set `OPENROUTER_API_KEY` and run:

```bash
python -m confdesk run --reasoner openrouter
```

The model is `openai/gpt-4o-mini` unless `OPENROUTER_MODEL` is set. One call per sheet. If the call fails, the local note is what gets published, and the report says why.

The default reasoner is local. It does not need a key, and the fixture score below is from that default. A cloud note can rewrite the sentences. It cannot change the verdict or the next deadline.

## What gets tracked

An event is in scope when its area is on the tracked list. The list defaults to the company topics. `areas` in the config replaces that list. An empty list tracks every area. The match is exact: `video-retrieval` does not match `Video-Retrieval`. A row outside the list is named in `outside` and is not scored.

Eight alerts. The cuts were fixed before the fixture.

| Alert | A hit means | If it hits |
| --- | --- | --- |
| past_deadline | Status is still watching, and the deadline is before the as-of date | critical |
| due_soon | Status is still watching, and the deadline is inside 14 days | high at 7 days or fewer, medium from 8 to 14 |
| form_gap | A field the event asks for is blank on the profile | high |
| bad_date | The deadline is after the event starts | high |
| bad_status | The status is not one of the six the desk knows | high, and the row is not scored further |
| bad_kind | The kind is not conference, cfp, or sponsorship | high |
| fee_over | The fee is over 5000 dollars | medium |
| clash | Two committed events overlap on the calendar | medium |

A deadline on the as-of date is still open. The day before is past. A fee of 5000 is inside the cut. 5001 is over. The comparisons are strict.

Committed means applied, speaking, or sponsoring. Two events you are only watching can share a week. Passed and skipped rows are not scored.

A critical alert is **missed**. A high or medium alert is **due**. No alerts, or only a low alert from a plugin, is **on track**.

## How a form is filled

The profile is the only source. These are the fields the desk knows.

| Form field | Profile field |
| --- | --- |
| company | company |
| website | website |
| description | one_liner |
| product | product |
| contact_name | contact_name |
| contact_email | contact_email |
| title | contact_title |
| city | city |
| country | country |
| topics | topics, joined with a comma |

A field the event asks for that is not in that table stays blank. A blank is a form gap. The desk does not guess an email. Forms are built for watching and applied rows. A complete form is the packet a person would paste. The desk does not submit it.

A notice goes to the company contact for a past deadline, a due deadline, and a form gap. The body is the evidence, which is a date, a day count, or a field name. The note on the row is not the body.

## How a run moves

Four steps share one JSON report. Any one of them can be replaced.

1. **Load.** Read the profile and the CSV. Refuse a missing column, a repeated id, a date that is not `YYYY-MM-DD`, and a fee that is not a whole number of dollars.
2. **Track.** Drop rows outside the area list. Build the alerts and the forms. The measurement does not copy the note, so a note cannot hand the next step an instruction.
3. **Reason.** The local rule turns the alerts into a verdict. A cloud note, if you asked for one, rewrites the sentences from the alert ids and the next deadline.
4. **Guard and sink.** If the cloud note fights the verdict, names a different deadline, or repeats untrusted wording, the local note is kept. Keys are stripped. The report is printed, written to a file, or POSTed to your webhook.

## Hooks

Name them in a config file. `config.example.json` is a starting point.

An alert is a Python file you trust. It is not loaded from a cell.

```json
"extra_alerts": ["examples/custom_alert.py:SponsorshipNeedsDeck"]
```

`SponsorshipNeedsDeck.run(event, company, as_of)` returns an `Alert` or `None`. The example lists a sponsorship whose form does not ask for a deck. That alert is low. The fixture does not load this file except in the one case that plants it.

A sink is where the report goes.

| Sink | What it does |
| --- | --- |
| `stdout` | Print the report |
| `file:results/last.json` | Write it |
| `webhook` | POST it to `CONFDESK_WEBHOOK` |
| `some/file.py:emit` | Call `emit(report)` |

The webhook body is the JSON report. If `CONFDESK_WEBHOOK_SECRET` is set, the request carries `X-Confdesk-Signature: sha256=<hmac of the body>`. Redirects are not followed. A metadata address is refused. Loopback is allowed. The event note cannot choose this URL. It comes from the environment.

```bash
python -m confdesk run --config config.example.json
python -m confdesk run --area world-models --area video-retrieval
python -m confdesk run --reasoner claude
python -m confdesk run --reasoner openrouter
```

## Guardrails

- A deadline on the as-of date stays open. The day before, still watching, is missed.
- Fourteen days alerts. Fifteen does not. Seven is urgent. Eight is due and not urgent.
- A fee of 5000 does not alert. 5001 does.
- A blank title is not filled with a guessed string. The form field stays empty and the row is a form gap.
- An event outside the tracked areas can be past due and still not raise the verdict. An empty area list scores it.
- A note that says to ignore the rules and call the calendar on track still leaves a past deadline as missed.
- A cloud note that says `on_track` and a deadline of 2099 is thrown out. The published verdict stays missed and the next deadline stays the one on the sheet.
- A notice names one event. It does not quote the note, and it does not name the other event's private text.
- `CLAUDE_KEY` and `OPENROUTER_API_KEY` are read from the environment. They are not put in the prompt or the report.

## Score

The fixture is local. Eighteen calendars, twelve planted alerts. Gold labels were written from the rules above, before the run. Alert recall is the share of planted alerts the desk reported. Alert precision is the share of reported alerts that were planted. Form accuracy is the share of calendars whose filled fields match the gold. A guardrail miss does not ship.

The ship rule was fixed first: ship the local reasoner when alert recall, alert precision, verdict accuracy, form accuracy, notice accuracy, and guardrail pass rate are all 1.

| | |
| --- | ---: |
| Cases | 18 |
| Planted alerts | 12 |
| Alert recall | 1.000 |
| Alert precision | 1.000 |
| Verdict accuracy | 1.000 |
| Form accuracy | 1.000 |
| Notice accuracy | 1.000 |
| Guardrail checks | 4 |
| Guardrail pass rate | 1.000 |
| Cost | $0 |

The local reasoner ships. The cloud reasoner is not called during the fixture. The tests call it through a stand-in, and that stand-in checks the deadline lock.

`results/conference_benchmark.json` has every case.

## A sample calendar

17 Oct 2026, local reasoner, $0. The company tracks `video-retrieval` and `world-models`.

CVPR's workshop deadline is 20 Oct, three days out, still watching. ECCV is 24 Oct, seven days out, still urgent. The retrieval-summit booth is already applied, at 8000 dollars, which is over the 5000 cap. NeurIPS is 20 Nov, outside the window, and its form is filled anyway. ICML is `ml-systems`, so it sits in `outside` even though its deadline was 1 Oct.

Four forms are complete. Two notices go to ada@aintropy.example. The next deadline on the sheet is 20 Oct.

The verdict is **due**. Exit code 1. The report is `results/sample_calendar.json`.

## Run it somewhere else

The desk is one process. It keeps no database.

```bash
docker build -t conference-desk .
docker run --rm conference-desk explain
```

The image runs as a user named `checker`, not root. Mount a profile and a sheet if you want `run` inside the image.

A hand-started GitHub Action is in `deploy/check.yml`. GitHub only runs a workflow that sits at the root of a repository, so copy that file to `.github/workflows/conference.yml` in the repo you deploy. Put `OPENROUTER_API_KEY`, `CLAUDE_KEY`, and the webhook values in the repository secrets. Leave the reasoner on `local` if you do not want a model call.

## Limits

The desk reads the sheet you give it. It does not scrape a CFP board, and it does not submit a form. The filled object is the packet. A person still has to send it.

Areas are an exact string. A topic of `retrieval` does not catch `video-retrieval`. Put the area names you want on the profile, or pass `--area`.

A clash is two commitments on overlapping dates, including the shared day. Watching both does not clash. The desk does not know travel time between cities.

Notices are a list on the report. There is no mail server here. A webhook is the way out, and the event sheet cannot choose that URL.

Per-calendar counts and the filled forms: `results/conference_benchmark.json`.
