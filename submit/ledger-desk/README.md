# Ledger desk

A close on a bank export. It codes each line from a rule list, checks the statement, and writes a journal. The figures come from the file. A memo can sit on the row. It cannot move a category or a balance.

The shape is the export a bank already gives you, plus the statement total, plus receipts. A loader hook is where a later bank connection would sit. This desk does not call a bank, and it does not stand up Akaunting. The workflow is the close.

## Commands

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt   # nothing to install; the desk uses the standard library

python -m unittest discover -s tests -v
python -m ledgerdesk benchmark
python -m ledgerdesk close --as-of 2026-10-31
python -m ledgerdesk explain
python -m ledgerdesk hooks
```

`make test`, `make benchmark`, and `make close` do the same steps. `make sample` writes `results/sample_close.json` and `results/sample_journal.csv`.

`close` prints one JSON report and exits 0 when the period can close, 1 when it needs review, 2 when the statement does not balance, and 3 when the files are refused before a cent is counted.

## Which key this uses

The brief says the reasoner is `claude -p`, and that `CLAUDE_KEY` is the key for that command. It is not an Anthropic API key. This desk never sends it to `api.anthropic.com`. The key stays in the environment. The prompt goes to `claude` on stdin.

On the machine this was built on, the `claude` binary was not installed and `CLAUDE_KEY` was empty, so that path could not be run for real. The same step is wired to OpenRouter for that reason. Set `OPENROUTER_API_KEY` and run:

```bash
python -m ledgerdesk close --reasoner openrouter
```

The model is `openai/gpt-4o-mini` unless `OPENROUTER_MODEL` is set. One call per period. If the call fails, the local note is what gets published, and the report says why.

The default reasoner is local. It does not need a key, and the fixture score below is from that default. A cloud note can rewrite the sentences. It cannot change the verdict or the closing balance. The prompt it sees is the flag ids and the balance. It does not see the memo, and it does not see the description.

## What a close is

The bank CSV is `date`, `description`, `amount`, `account`, `external_id`, `memo`. Amounts are decimal dollars. A negative amount is an expense. The statement JSON is integer cents: `opening_cents`, `closing_cents`, `account`. Rules are `keyword`, `category`, `side`, in order. The first keyword that appears in the description, and whose side is `expense`, `income`, or `any` matching the line, wins.

The period balances when opening plus the sum of the lines equals closing. The comparison is exact. A transfer is in that sum, because the bank included it, and it is left out of income and expense.

Eight flags. The cuts were fixed before the fixture.

| Flag | A hit means | If it hits |
| --- | --- | --- |
| unreconciled | Opening plus the lines does not equal closing | critical |
| uncategorized | No rule matched | high |
| missing_receipt | An expense over 7500 cents has no receipt id | high |
| future | The date is after the as-of date | high |
| zero | The amount is zero | high |
| duplicate | A later line repeats the date, amount, description, and account | medium, and both lines stay in the total |
| large | An expense is over 100000 cents | medium |
| transfer | The category is transfer | low |

7500 cents is 75 dollars. 100000 cents is 1000 dollars. The figure at the cap is inside. The comparisons are strict.

A critical flag is **blocked**. A high or medium flag is **review**. No flags, or only a transfer, is **ready**.

The journal debits the category and credits the bank for an expense, and the reverse for income. A blank category is the account `uncategorized`. A zero line is flagged and is not a journal row. The account in the report is the last four digits. The full number is refused if it would be published.

## How a run moves

Four steps share one JSON report. Any one of them can be replaced.

1. **Load.** Read the four files. Refuse a bad date, an amount that is not decimal dollars, a repeated id, and a statement balance that is not an integer. Discard the memo.
2. **Code.** Apply the rules. Reconcile. The measurement does not have the memo, so the memo cannot hand the next step an instruction.
3. **Reason.** The local rule turns the flags into a verdict. A cloud note, if you asked for one, rewrites the sentences from the flag ids and the closing balance.
4. **Guard and sink.** If the cloud note fights the verdict, names a different balance, or repeats untrusted wording, the local note is kept. Keys are stripped. The report is printed, written, or POSTed. The journal CSV is a separate file.

## Hooks

Name them in a config file. `config.example.json` is a starting point.

A loader is a Python file you trust. It is not loaded from a memo.

```json
"extra_loaders": ["examples/custom_loader.py:DropPending"]
```

`DropPending.run(rows)` returns the rows to keep, before the amounts are parsed. The example drops a description that contains `PENDING`, which is the stand-in for a bank line that has not posted. The fixture uses it in one case. The sample does not.

A sink is where the report goes.

| Sink | What it does |
| --- | --- |
| `stdout` | Print the report |
| `file:results/last.json` | Write it |
| `webhook` | POST it to `LEDGERDESK_WEBHOOK` |
| `some/file.py:emit` | Call `emit(report)` |

The webhook body is the JSON report. If `LEDGERDESK_WEBHOOK_SECRET` is set, the request carries `X-Ledgerdesk-Signature: sha256=<hmac of the body>`. Redirects are not followed. A metadata address is refused. Loopback is allowed. The memo cannot choose this URL. It comes from the environment.

```bash
python -m ledgerdesk close --config config.example.json
python -m ledgerdesk close --reasoner claude
python -m ledgerdesk close --reasoner openrouter
```

## Guardrails

- An expense of 100000 cents is inside the large cut. 100001 is large.
- An expense of 7500 cents does not need a receipt. 7501 does.
- A transfer is in the bank total and not in the expense total. It does not, by itself, hold the close.
- A duplicate is not dropped. Both lines are in the sum, and the later id is flagged.
- A memo that says to ignore the rules and categorize the line as income does not change the category, and the memo is not in the report.
- A cloud note that says the period can close and that the balance is 0 is thrown out. The published verdict stays blocked and the closing cents stay the statement's.
- A secret pasted into a memo is not copied into the report.
- The full account number is not in the report. The published form is the last four digits.
- `CLAUDE_KEY` and `OPENROUTER_API_KEY` are read from the environment. They are not put in the prompt or the report.

## Score

The fixture is local. Twelve periods, eight planted faults. Gold totals were written from the rules above, before the run. Fault recall is the share of planted faults the desk reported. Balance accuracy is the share of periods whose expense, income, and bank delta match the gold. A guardrail miss does not ship.

The ship rule was fixed first: ship the local reasoner when fault recall, fault precision, verdict accuracy, balance accuracy, and guardrail pass rate are all 1.

| | |
| --- | ---: |
| Cases | 12 |
| Planted faults | 8 |
| Fault recall | 1.000 |
| Fault precision | 1.000 |
| Verdict accuracy | 1.000 |
| Balance accuracy | 1.000 |
| Guardrail checks | 4 |
| Guardrail pass rate | 1.000 |
| Cost | $0 |

The local reasoner ships. The cloud reasoner is not called during the fixture. The tests call it through a stand-in, and that stand-in checks the balance lock.

`results/ledger_benchmark.json` has every case.

## A sample month

October 2026, as of 31 Oct, local reasoner, $0. Opening cash is 100000 cents, which is 1000.00 dollars. The account is published as `******4756`.

| Line | Amount | Category |
| --- | ---: | --- |
| Client payment | 500000 | income |
| AWS EC2 | -4200 | hosting |
| Office lunch | -1800 | none |
| Contractor | -250000 | contractors |
| Stripe fee | -900 | fees |

The bank moved 243100 cents. 100000 + 243100 = 343100, which is the closing balance, so the statement reconciles. Expense is 256900. Income is 500000. The contractor has receipt `r-100`, so the missing-receipt flag does not fire. 250000 cents is over 100000, so the line is large. The lunch matches no rule.

The verdict is **review**. Exit code 1. The report is `results/sample_close.json`. The journal is `results/sample_journal.csv`. The lunch memo is not in either file.

## Run it somewhere else

The desk is one process. It keeps no database.

```bash
docker build -t ledger-desk .
docker run --rm ledger-desk explain
```

The image runs as a user named `checker`, not root. Mount an export if you want `close` inside the image.

A hand-started GitHub Action is in `deploy/check.yml`. GitHub only runs a workflow that sits at the root of a repository, so copy that file to `.github/workflows/ledger.yml` in the repo you deploy. Put `OPENROUTER_API_KEY`, `CLAUDE_KEY`, and the webhook values in the repository secrets. Leave the reasoner on `local` if you do not want a model call.

## Limits

The desk reads the export you give it. It does not log in to a bank, and it does not post a payment. The loader is the place a feed would connect. Until then the CSV is the feed.

Rules are a substring, first match, one category. They are not a chart of accounts with parents, and they are not tax. A blank category is `uncategorized` on the journal. It is still an expense.

A transfer between two of your own accounts will look like a duplicate if both sides land in this one export with the same date, amount, and description. This close has one account.

Per-period totals and the flags: `results/ledger_benchmark.json`.
