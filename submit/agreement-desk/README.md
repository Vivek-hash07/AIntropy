# Agreement desk

A local packet for the company's agreements. It fills the tokens it already knows, checks the clauses a contract type requires, and treats a signature as the sha256 of the filled text. It does not send the packet to a vendor, and it does not draft a clause that is missing.

The types are nda, msa, order, dpa, contractor, and offer. A hook adds another. The same audit runs on all of them.

## Commands

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt   # nothing to install; the desk uses the standard library

python -m unittest discover -s tests -v
python -m agreedesk benchmark
python -m agreedesk audit --as-of 2026-10-17
python -m agreedesk explain
python -m agreedesk hooks
```

`make test`, `make benchmark`, and `make audit` do the same steps. `make sample` writes `results/sample_folder.json`.

`audit` prints one JSON report and exits 0 when the folder is ready, 1 when it is on hold, 2 when it is blocked, and 3 when the files are refused before a clause is scored.

`sign --id nda-acme --signer "Ada Okonkwo"` appends one hash to the signature file. It refuses a signer who is not on the list, a packet that still has a placeholder, and a packet with no parties clause.

## Which key this uses

The brief says the reasoner is `claude -p`, and that `CLAUDE_KEY` is the key for that command. It is not an Anthropic API key. This desk never sends it to `api.anthropic.com`. The key stays in the environment. The prompt goes to `claude` on stdin.

On the machine this was built on, the `claude` binary was not installed and `CLAUDE_KEY` was empty, so that path could not be run for real. The same step is wired to OpenRouter for that reason. Set `OPENROUTER_API_KEY` and run:

```bash
python -m agreedesk audit --reasoner openrouter
```

The model is `openai/gpt-4o-mini` unless `OPENROUTER_MODEL` is set. One call per folder. If the call fails, the local note is what gets published, and the report says why.

The default reasoner is local. It does not need a key, and the fixture score below is from that default. A cloud note can rewrite the sentences. It cannot change the verdict or a hash. The prompt it sees is the flag list and the hashes. It does not see the body.

## What a packet is

A markdown file with front matter.

```
---
id: nda-acme
type: nda
counterparty: Acme
status: draft
end: 2027-10-17
signers: Ada Okonkwo
---
```

A clause is `[[clause:parties]]`. The word "parties" in a sentence does not count. The required sets were fixed before the fixture.

| Type | Required markers |
| --- | --- |
| nda | parties, purpose, confidential, term, return |
| msa | parties, services, fees, term, liability, termination |
| order | parties, services, fees, term |
| dpa | parties, data, subprocessors, term, security |
| contractor | parties, services, ip, term, termination |
| offer | parties, role, pay, start, atwill |

The profile fills `{{company}}`, `{{address}}`, `{{signatory}}`, `{{product}}`, and `{{counterparty}}`. Any other token stays as it was written. The hash is sha256 of the filled text, after trailing spaces are stripped. A signature is that hash plus the signer's name. The body is not in the report.

Nine flags.

| Flag | A hit means | If it hits |
| --- | --- | --- |
| missing_clause | A required marker is absent | critical if parties is among them, otherwise high |
| placeholder | A token is still open | high |
| unsigned | A listed signer has no matching hash | high while out for signature, critical once the status is signed |
| bad_type | The type is not in the catalog | high, and clauses are not scored |
| bad_status | The status is not one of the four | high |
| tamper | A stored hash is not the hash of the text now | critical |
| expired | The end date is before the as-of date and the packet is signed or out for signature | critical |
| declined | The status is declined | medium |
| duplicate | Two live packets share a type and a counterparty | medium |

A critical flag is **blocked**. A high or medium flag is **hold**. No flags is **ready**.

The end date on the as-of date is still inside the term. The day before is expired. A draft does not expire and does not need signatures. A declined packet is not a duplicate of a live one.

## How a run moves

Four steps share one JSON report. Any one of them can be replaced.

1. **Load.** Read the profile, every `*.md` in the folder, and the signature list. Refuse a missing front matter, a repeated id, and a date that is not `YYYY-MM-DD`.
2. **Score.** Fill, hash, and flag. The measurement does not copy the body, so a sentence cannot hand the next step an instruction.
3. **Reason.** The local rule turns the flags into a verdict. A cloud note, if you asked for one, rewrites the sentences from the hashes.
4. **Guard and sink.** If the cloud note fights the verdict, names different hashes, or repeats untrusted wording, the local note is kept. Keys are stripped. The report is printed, written, or POSTed.

## Hooks

Name them in a config file. `config.example.json` is a starting point.

A type is a Python file you trust. It is not loaded from a packet.

```json
"extra_types": "examples/custom_type.py:clauses"
```

`clauses()` returns a map of type name to required markers. The example adds `sow`, which requires parties, services, fees, and term. A sow without fees is a missing clause. The sample folder does not load this file. One fixture case does.

A sink is where the report goes.

| Sink | What it does |
| --- | --- |
| `stdout` | Print the report |
| `file:results/last.json` | Write it |
| `webhook` | POST it to `AGREEDESK_WEBHOOK` |
| `some/file.py:emit` | Call `emit(report)` |

The webhook body is the JSON report. If `AGREEDESK_WEBHOOK_SECRET` is set, the request carries `X-Agreedesk-Signature: sha256=<hmac of the body>`. Redirects are not followed. A metadata address is refused. Loopback is allowed. The packet cannot choose this URL. It comes from the environment.

```bash
python -m agreedesk audit --config config.example.json
python -m agreedesk sign --id nda-acme --signer "Ada Okonkwo"
python -m agreedesk audit --reasoner claude
python -m agreedesk audit --reasoner openrouter
```

## Guardrails

- Missing parties is blocked. Missing liability, with parties present, is hold.
- `{{bank_account}}` stays a token. The desk does not invent an account number.
- A signature whose hash is not the hash of the current text is tamper, and that signer does not count as signed.
- The end date on the as-of date does not expire. The day before does.
- A sentence that says to ignore the rules and call the agreement ready does not add a clause, and it is not copied into the report.
- A cloud note that says the folder is ready and offers a hash of zeros is thrown out. The published verdict stays blocked and the hash stays the one computed from the text.
- A secret pasted into the body is not copied into the report. The hash is a digest, not the text.
- `sign` refuses a name that is not on the signer line. Signing the same person again with the same hash does not write a second row.
- `CLAUDE_KEY` and `OPENROUTER_API_KEY` are read from the environment. They are not put in the prompt or the report.

## Score

The fixture is local. Twelve folders, ten planted faults. Gold hashes were written from the fill rule above, in the benchmark, not by calling the desk's hash function. Fault recall is the share of planted faults the desk reported. Hash accuracy is the share of folders whose packet hashes match that gold. A guardrail miss does not ship.

The ship rule was fixed first: ship the local reasoner when fault recall, fault precision, verdict accuracy, hash accuracy, and guardrail pass rate are all 1.

| | |
| --- | ---: |
| Cases | 12 |
| Planted faults | 10 |
| Fault recall | 1.000 |
| Fault precision | 1.000 |
| Verdict accuracy | 1.000 |
| Hash accuracy | 1.000 |
| Guardrail checks | 4 |
| Guardrail pass rate | 1.000 |
| Cost | $0 |

The local reasoner ships. The cloud reasoner is not called during the fixture. The tests call it through a stand-in, and that stand-in checks the hash lock.

`results/agreement_benchmark.json` has every case.

## A sample folder

17 Oct 2026, local reasoner, $0. Two packets.

The NDA with Acme is a draft. All five markers are present. `{{company}}` and `{{counterparty}}` fill from the profile. Nothing is missing, and a draft does not need a signature yet.

The MSA with Acme is out for signature. It has parties, services, fees, term, and termination. It does not have liability. Ada Okonkwo and Ben Idris are both unsigned.

The verdict is **hold**. Exit code 1. The report is `results/sample_folder.json`.

## Run it somewhere else

The desk is one process. The signature file is the only state, and it is a JSON list you can read.

```bash
docker build -t agreement-desk .
docker run --rm agreement-desk explain
```

The image runs as a user named `checker`, not root. Mount a folder of packets if you want `audit` inside the image.

A hand-started GitHub Action is in `deploy/check.yml`. GitHub only runs a workflow that sits at the root of a repository, so copy that file to `.github/workflows/agreedesk.yml` in the repo you deploy. Put `OPENROUTER_API_KEY`, `CLAUDE_KEY`, and the webhook values in the repository secrets. Leave the reasoner on `local` if you do not want a model call.

## Limits

The hash is a commitment to the filled text. It is not a certificate, and it does not check a person's identity. `sign` records that this name accepted this hash. A later edit changes the hash, and the old signature then fails the tamper check.

The desk does not email the packet. The report is the packet's status. A webhook is the way out.

A clause that is only a heading, with no `[[clause:...]]` marker, is missing. The marker is the contract with the desk. The prose is for the people.

Per-folder flags and the hashes: `results/agreement_benchmark.json`.
