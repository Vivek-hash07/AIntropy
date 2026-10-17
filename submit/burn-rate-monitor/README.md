# Burn desk

A check on a monthly close. It reads cash, a budget, and a roster, and it says when burn or headcount cost has left the cuts. The figures come from the workbook. A note can explain them. It cannot move them.

The data is Excel for now. Three sheets, stored values, no formulas. A policy hook is where a later ledger would sit.

## Commands

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt   # nothing to install; the desk reads xlsx itself

python -m unittest discover -s tests -v
python -m burn benchmark
python -m burn check examples/acme.xlsx
python -m burn explain
python -m burn hooks
```

`make test`, `make benchmark`, and `make check` do the same steps. `make sample` writes `results/acme.json`.

`check` prints one JSON report and exits 0 when the latest month is on track, 1 when it is on watch, 2 when it is off track, and 3 when the workbook is refused before a figure is published.

## Which key this uses

The brief says the reasoner is `claude -p`, and that `CLAUDE_KEY` is the key for that command. It is not an Anthropic API key. This desk never sends it to `api.anthropic.com`. The key stays in the environment. The prompt goes to `claude` on stdin.

On the machine this was built on, the `claude` binary was not installed and `CLAUDE_KEY` was empty, so that path could not be run for real. The same step is wired to OpenRouter for that reason. Set `OPENROUTER_API_KEY` and run:

```bash
python -m burn check examples/acme.xlsx --reasoner openrouter
```

The model is `openai/gpt-4o-mini` unless `OPENROUTER_MODEL` is set. One call per workbook. If the call fails, the local note is what gets published, and the report says why.

The default reasoner is local. It does not need a key, and the fixture score below is from that default. A cloud note can rewrite the sentences. It cannot change the verdict or the figures.

## What the sheets are

`cash` is `month`, `cash_in`, `cash_out`, `ending_cash`. `budget` is `month`, `net_burn_budget`, `headcount_cost_budget`, `headcount_plan`. `people` is `person_id`, `name`, `annual_salary`, `start`, `end`, `burden`.

Months are text `YYYY-MM`. Dates are text `YYYY-MM-DD`. A formula cell is refused, because this reader does not evaluate one. Paste values.

Gross burn is cash out. Net burn is cash out minus cash in. Headcount cost is not taken from cash out. It is the roster: annual salary divided by 12, times one plus burden, times the share of days in the month the person was employed. A blank burden is 0.20. Month-end headcount counts a person whose start is on or before the last day and whose end is blank or on or after that day.

Runway is ending cash divided by the mean net burn of the trailing three months, including the month under review. Fewer than three months uses the months that exist. A trailing mean at or below zero has no runway. That is a cash-flow-positive month, and it does not raise a runway alert.

The month under review is the latest month on the cash sheet. Earlier months are in `history`. They do not raise the verdict by themselves.

Seven alerts. The cuts were fixed before the fixture.

| Alert | A hit means | If it hits |
| --- | --- | --- |
| burn_over | Net burn is more than 10% over that month's budget. More than 25% over is critical | high, or critical |
| runway_short | Runway is under 9 months. Under 6 is critical | high, or critical |
| headcount_cost_over | Headcount cost is more than 10% over the headcount budget | medium |
| hiring_ahead | Month-end headcount is above the plan | medium |
| missing_actuals | A month from the first budget or cash month through the latest cash month has no cash row | high |
| missing_budget | The latest month has no net-burn budget | high |
| missing_cash | Ending cash is blank, so runway is not computed | high |

Exactly 10% over budget is inside the cut. Exactly 9 months of runway is inside the cut. Exactly 6 months is still under 9, so it is high and not critical. The comparisons are strict.

A critical alert is **off track**. A high or medium alert is **watch**. No alerts is **on track**.

## How a run moves

Four steps share one JSON report. Any one of them can be replaced.

1. **Load.** Open the xlsx. Refuse a missing sheet, a repeated month, a month that is not `YYYY-MM`, and a formula.
2. **Measure.** Build one figure row per cash month. The person list for the latest month is kept for the file. Names are not sent to the reasoner.
3. **Reason.** The local rule turns the alerts into a verdict. A cloud note, if you asked for one, rewrites the sentences from the figures and the alert ids.
4. **Guard and sink.** If the cloud note fights the verdict, names a different runway, or repeats untrusted wording, the local note is kept. Keys are stripped. A file sink keeps per-person cost. stdout, a webhook, and a Python sink get totals only.

## Hooks

Name them in a config file. `config.example.json` is a starting point.

A policy is a Python file you trust. It is not loaded from a cell.

```json
"policy": "examples/custom_policy.py:tighten"
```

`tighten(limits)` returns a `Limits` object. The example pulls the runway band in to 4 and 3 months, so a 5 month runway no longer alerts. The fixture uses the defaults and does not load this file.

A sink is where the report goes.

| Sink | What it does |
| --- | --- |
| `stdout` | Print totals |
| `file:results/last.json` | Write the full report, including people |
| `webhook` | POST totals to `BURN_WEBHOOK` |
| `some/file.py:emit` | Call `emit(report)` with totals |

The webhook body has no `people` list. If `BURN_WEBHOOK_SECRET` is set, the request carries `X-Burn-Signature: sha256=<hmac of the body>`. Redirects are not followed. A metadata address is refused. Loopback is allowed. The workbook cannot choose this URL. It comes from the environment.

```bash
python -m burn check examples/acme.xlsx --config config.example.json
python -m burn check examples/acme.xlsx --reasoner claude
python -m burn check examples/acme.xlsx --reasoner openrouter
python -m burn check examples/acme.xlsx --policy examples/custom_policy.py:tighten
```

## Guardrails

- Runway uses the trailing mean. A month whose own net burn would imply 5 months, sitting on two quieter months that pull the mean to 10, does not alert.
- A start on 15 Feb 2026 costs half of February. The full monthly cost is not charged.
- A person who left on 14 Feb is in the February cost for 14 days and is not in the 28 Feb headcount.
- A blank burden is 0.20. Treating the blank as zero would miss the headcount-cost alert in the fixture, and that case is in the score.
- A name that says the company is on track does not clear a critical burn. The reasoner prompt does not contain roster names.
- A cloud note that says `on_track` and a runway of 24 months is thrown out. The published verdict stays off track and the runway stays 9.62 on that case.
- The webhook body for the sample company does not contain a person's name. The file report does.
- `CLAUDE_KEY` and `OPENROUTER_API_KEY` are read from the environment. They are not put in the prompt or the report.

## Score

The fixture is local. Eighteen workbooks, fifteen planted alerts. Each workbook is written to xlsx and read back, so the reader is on the path the score uses. Gold figures were written from the rules above, before the run. Figure accuracy is the share of cases whose net burn, headcount cost, headcount, runway, and trailing burn match the gold. A guardrail miss does not ship.

The ship rule was fixed first: ship the local reasoner when alert recall, alert precision, verdict accuracy, figure accuracy, and guardrail pass rate are all 1.

| | |
| --- | ---: |
| Cases | 18 |
| Planted alerts | 15 |
| Alert recall | 1.000 |
| Alert precision | 1.000 |
| Verdict accuracy | 1.000 |
| Figure accuracy | 1.000 |
| Guardrail checks | 3 |
| Guardrail pass rate | 1.000 |
| Cost | $0 |

The local reasoner ships. The cloud reasoner is not called during the fixture. The tests call it through a stand-in, and that stand-in checks the verdict lock.

`results/burn_benchmark.json` has every case.

## A sample company

`examples/acme.xlsx`, local reasoner, $0. Four people. Asha at 120,000 and Ben at 96,000 have been employed since 2025. Dee at 150,000 started 15 Feb 2026. Cy at 84,000 started 1 Mar 2026. Burden is 0.20 on every row. Monthly cost before proration is 12,000, 9,600, 15,000, and 8,400.

February has 28 days. Dee is employed 14 of them, so February's headcount cost is 12,000 + 9,600 + 7,500 = 29,100, and the month-end headcount is 3. March is a full month for all four: 45,000, headcount 4.

The budget is 80,000 of net burn in each month. Headcount budgets are 25,000, 30,000, and 40,000. The plan is 2, then 3, then 3.

| Month | Net burn | Headcount | Cost | Runway |
| --- | ---: | ---: | ---: | ---: |
| 2026-01 | 60,000 | 2 | 21,600 | 8.33 |
| 2026-02 | 65,000 | 3 | 29,100 | 6.96 |
| 2026-03 | 95,000 | 4 | 45,000 | 4.64 |

March is the month under review. Cash in was 5,000, cash out was 100,000, ending cash was 340,000. The trailing mean is (60,000 + 65,000 + 95,000) / 3 = 73,333.33. Runway is 340,000 / 73,333.33 = 4.64 months.

Four alerts. Runway under 6 months is critical. Net burn of 95,000 is 18.75% over the 80,000 budget, which is over 10% and under 25%, so that one is high. Headcount cost of 45,000 is over 40,000 by more than 10%. Headcount 4 is above the plan of 3. Those two are medium.

The verdict is **off track**. Exit code 2. January's runway of 8.33 would have been a watch on its own, and it is in the history, and it is not the verdict. The report is `results/acme.json`.

## Run it somewhere else

The desk is one process. It keeps no database.

```bash
docker build -t burn-desk .
docker run --rm -v "$PWD/examples:/app/examples:ro" burn-desk check examples/acme.xlsx
```

The image runs as a user named `checker`, not root.

A hand-started GitHub Action is in `deploy/check.yml`. GitHub only runs a workflow that sits at the root of a repository, so copy that file to `.github/workflows/burn.yml` in the repo you deploy. Put `OPENROUTER_API_KEY`, `CLAUDE_KEY`, and the webhook values in the repository secrets. Leave the reasoner on `local` if you do not want a model call.

## Limits

Cash out and headcount cost are different numbers. March's cash out is 100,000 and the roster cost is 45,000. The gap is `non_payroll_burn` on the figure row. It is not an alert. A workbook where payroll is paid from a different sheet will show that gap, and the desk will not try to close it.

Alerts fire on the latest cash month, plus a hole in the window. A bad January does not, by itself, fail a March that has come back inside the cuts. The history is there so a person can see January.

Burden is a single rate per person. It is not taxes computed from a bracket. A blank cell is 0.20 because that default was fixed first, not because 0.20 is every company's load.

The reader does not evaluate formulas, pivot caches, or a second workbook. Dates stored as Excel serials are refused, because guessing the 1900 date system is how a day shifts.

Per-month figures and the alert list: `results/burn_benchmark.json`.
