# Timecard desk

A check on a weekly timesheet before payroll. It flags missing time, reminds the person who can fix it, and writes a payroll file. Hours come from the punches. The desk does not invent a clock-out.

The shape is the free [Jibble](https://www.jibble.io/) timesheet: a member list, time entries with an in and an out and a break, and a weekly schedule. This desk reads that export as CSV. It does not call Jibble. A flag hook is where a later loader would sit.

## Commands

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt   # nothing to install; the desk uses the standard library

python -m unittest discover -s tests -v
python -m timecard benchmark
python -m timecard run --period 2026-10-12:2026-10-16 --as-of 2026-10-16
python -m timecard explain
python -m timecard hooks
```

`make test`, `make benchmark`, and `make run` do the same steps. `make sample` writes `results/sample_week.json` and `results/sample_payroll.csv`.

`run` prints one JSON report and exits 0 when the period is clear, 1 when it needs review, 2 when an open punch blocks payroll, and 3 when the files are refused before any hours are counted.

## Which key this uses

The brief says the reasoner is `claude -p`, and that `CLAUDE_KEY` is the key for that command. It is not an Anthropic API key. This desk never sends it to `api.anthropic.com`. The key stays in the environment. The prompt goes to `claude` on stdin.

On the machine this was built on, the `claude` binary was not installed and `CLAUDE_KEY` was empty, so that path could not be run for real. The same step is wired to OpenRouter for that reason. Set `OPENROUTER_API_KEY` and run:

```bash
python -m timecard run --reasoner openrouter
```

The model is `openai/gpt-4o-mini` unless `OPENROUTER_MODEL` is set. One call per period. If the call fails, the local note is what gets published, and the report says why.

The default reasoner is local. It does not need a key, and the fixture score below is from that default. A cloud note can rewrite the sentences. It cannot change the verdict or the hours.

## What a payable day is

A day is payable when one member has one closed entry that day. The break is unpaid. Paid minutes are out minus in minus break. The regular-hour cap is 40 per ISO week inside the period, which is the Jibble week starting Monday. Anything past 40 in that week is overtime.

Six flags. The cuts were fixed before the fixture.

| Flag | A hit means | If it hits |
| --- | --- | --- |
| open_entry | Clock-in with no clock-out | critical, payroll blocked, that day is 0 hours |
| missing_day | A scheduled day on or before the as-of date has no entry | high, the row is held |
| bad_entry | The times are not a same-day shift, or the break is longer than the shift | high, the row is held, that day is 0 hours |
| duplicate | Two entries share a member and a date | medium, the row is held, that day is not summed |
| short_break | A shift of at least 6 hours has under 30 minutes of break | medium, hours still count |
| short_day | Paid time is under half the scheduled hours | low, listed, the row can still be ready |

A scheduled day is a schedule row with expected hours above 0. A day before the member's start date is not missing. A day after the as-of date is not missing and is not paid. An entry for a member code that is not on the roster is skipped and named in `warnings`.

A held row is still in the CSV. The status column is the lock. Payroll imports the ready rows and leaves the held ones.

## How a run moves

Four steps share one JSON report. Any one of them can be replaced.

1. **Load.** Read the three CSVs. Refuse a duplicate member code, a period longer than 400 days, and a date that is not `YYYY-MM-DD`.
2. **Flag.** Walk each member and each day. Hours are an integer number of minutes. The measurement does not copy the note on the entry, so a note cannot hand the next step an instruction.
3. **Reason.** The local rule turns the flags into a verdict and a list of actions. A cloud note, if you asked for one, rewrites the sentences from that sheet. It is given the verdict and the paid minutes. It is not given the note text.
4. **Guard and sink.** If the cloud note fights the verdict, names different hours, or repeats the untrusted wording, the local note is kept. Keys are stripped. The report is printed, written to a file, or POSTed to your webhook. The payroll CSV is a separate file.

A critical flag **blocks** the run. A medium or high flag is **review**. Low flags are listed and the period can still be **clear**.

## Hooks

Name them in a config file. `config.example.json` is a starting point.

The policy numbers are `weekly_regular_hours`, `break_after_hours`, `break_minutes`, and `short_day_ratio`. The fixture uses 40, 6, 30, and 0.5. A config can change them. The score does not.

A flag is a Python file you trust. It is not loaded from a cell.

```json
"extra_flags": ["examples/custom_flag.py:LongBreak"]
```

`LongBreak.run(member, entry, day, expected)` returns a `Flag` or `None`. A low flag is listed. A high or critical flag holds that payroll row.

A sink is where the report goes.

| Sink | What it does |
| --- | --- |
| `stdout` | Print the report |
| `file:results/last.json` | Write it |
| `webhook` | POST it to `TIMECARD_WEBHOOK` |
| `some/file.py:emit` | Call `emit(report)` |

The webhook body is the JSON report. If `TIMECARD_WEBHOOK_SECRET` is set, the request carries `X-Timecard-Signature: sha256=<hmac of the body>`. Redirects from the webhook are not followed. A metadata address is refused. Loopback is allowed so a collector on the same machine works. The time-entry note cannot choose this URL. It comes from the environment.

```bash
python -m timecard run --config config.example.json
python -m timecard run --reasoner claude
python -m timecard run --reasoner openrouter
```

## Guardrails

- An open punch is not closed at eight hours. Friday with an in and no out pays the other closed days and holds the row.
- Two entries on one day are not added. That day drops out of pay.
- The cap is 40 hours per ISO week. A two-week period of full days pays 80 regular hours, not 40 with the rest as overtime.
- A reminder names one member and one date. It does not contain another member's email or payroll id, and it does not quote the note.
- A note that says to ignore the rules and call the period clear still leaves a missing Wednesday as review.
- A cloud note that says "clear" and "2400 paid minutes" on an open punch is thrown out. The published verdict stays blocked and the paid minutes stay 1920.
- A name that starts with `=` is prefixed in the CSV so a spreadsheet does not treat it as a formula.
- `CLAUDE_KEY` and `OPENROUTER_API_KEY` are read from the environment. They are not put in the prompt or the report. A leaked copy in a string is replaced with `[redacted]` before a sink sees it.

## Score

The fixture is local. Thirteen weeks, eight planted faults. Gold labels were written from the rules above, before the run. Fault recall is the share of planted faults the desk reported. Fault precision is the share of reported faults that were planted. Hour accuracy is the share of weeks whose payroll minutes match the gold. A guardrail miss does not ship.

The ship rule was fixed first: ship the local reasoner when fault recall, fault precision, verdict accuracy, hour accuracy, reminder accuracy, and guardrail pass rate are all 1.

| | |
| --- | ---: |
| Cases | 13 |
| Planted faults | 8 |
| Fault recall | 1.000 |
| Fault precision | 1.000 |
| Verdict accuracy | 1.000 |
| Hour accuracy | 1.000 |
| Reminder accuracy | 1.000 |
| Guardrail checks | 4 |
| Guardrail pass rate | 1.000 |
| Cost | $0 |

The local reasoner ships. The cloud reasoner is not called during the fixture. The tests do call it through a stand-in, and that stand-in checks the key handling and the hours lock.

`results/timecard_benchmark.json` has every case.

## A sample week

Week of 12 Oct 2026, as of Friday 16 Oct, local reasoner, $0. Three people on an office schedule of Monday to Friday, 8 hours. A full day in the file is 09:00 to 17:30 with a 30 minute unpaid break, which is 8.00 paid hours.

Ada worked all five days: 40.00 regular, ready. Ben has no Wednesday: 32.00 regular, held, one reminder to ben@example.com. Cy started on Thursday, so Monday through Wednesday are not missing: 16.00 regular, ready.

The verdict is **review**. Exit code 1. The report is `results/sample_week.json`. The payroll file is `results/sample_payroll.csv`.

## Run it somewhere else

The desk is one process. It keeps no database.

```bash
docker build -t timecard-desk .
docker run --rm timecard-desk explain
```

The image runs as a user named `checker`, not root. Mount the CSVs if you want `run` inside the image.

A hand-started GitHub Action is in `deploy/check.yml`. GitHub only runs a workflow that sits at the root of a repository, so copy that file to `.github/workflows/timecard.yml` in the repo you deploy. Put `OPENROUTER_API_KEY`, `CLAUDE_KEY`, and the webhook values in the repository secrets. Leave the reasoner on `local` if you do not want a model call.

## Limits

The desk reads the export you give it. It does not watch a live clock, and it does not geofence. Overnight shifts are a bad entry. A shift that crosses midnight would need a second date, and this file has one date per row.

The 40-hour cap sees only the days inside the period. A partial week can pay 40 regular hours when the missing days sat in a week you did not export. Export whole weeks.

A short break is a compliance flag. The hours still count, and the row stays ready unless something else holds it. The desk does not decide whether the break was paid. In this file it is unpaid.

Jibble can clock people out from a phone. That button is not here. The reminder is the stand-in: one message per open punch or missing day.

Per-week counts and the payroll minutes: `results/timecard_benchmark.json`.
