# Website desk

A check that says whether a site is up, safe to open, and basically usable. The probes do the looking. A short note says what to fix. The probes stay in charge of the verdict.

## Commands

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt   # nothing to install; the desk uses the standard library

python -m unittest discover -s tests -v
python -m site_health benchmark
python -m site_health check https://example.com
python -m site_health explain
python -m site_health hooks
```

`make test`, `make benchmark`, and `make check URL=https://example.com` run the same steps.

`check` prints one JSON report and exits 0 when the site is healthy, 1 when it is degraded, 2 when it is down, and 3 when the URL is refused before any request.

## Which key this uses

The brief says the reasoner is `claude -p`, and that `CLAUDE_KEY` is the key for that command. It is not an Anthropic API key. This desk never sends it to `api.anthropic.com`. The key stays in the environment. The prompt goes to `claude` on stdin.

On the machine this was built on, the `claude` binary was not installed and `CLAUDE_KEY` was empty, so that path could not be run for real. The same step is wired to OpenRouter for that reason. Set `OPENROUTER_API_KEY` and run:

```bash
python -m site_health check https://example.com --reasoner openrouter
```

The model is `openai/gpt-4o-mini` unless `OPENROUTER_MODEL` is set. One call per site, a few hundred tokens. At the public mini price that is well under a cent. If the call fails, the local note is what gets published, and the report says why.

The default reasoner is local. It does not need a key, and the fixture score below is from that default. A cloud note can rewrite the sentences. It cannot change the verdict.

## What healthy means

A visitor can load the page, the connection is fit to trust, and the page has the basics. Eighteen checks. Each one is a pass, a fail, or not applicable.

| Check | A fail means | If it fails |
| --- | --- | --- |
| status | The page did not return a successful response | critical on a 5xx or no response, high on a 4xx |
| latency | First byte took more than 1.5 seconds | medium |
| https | The final URL is not https | high, unless you passed `--allow-http` |
| cert | The certificate is bad, expired, or close to expiry | critical if expired or untrusted, high under 14 days, medium under 30 |
| hsts | An https response has no Strict-Transport-Security | medium |
| nosniff | No `X-Content-Type-Options: nosniff` | low |
| framing | No frame policy | low |
| compression | A body over 8 KB is uncompressed | low |
| title | No title | medium |
| description | No meta description | low |
| viewport | No viewport tag | medium |
| language | The html tag has no lang | low |
| h1 | Not exactly one h1 | low |
| noindex | The homepage says noindex | high |
| robots | `Disallow: /` for everyone, or the file is missing | high if the site is blocked, low if the file is missing |
| sitemap | `/sitemap.xml` is missing or not a sitemap | low |
| links | A same-origin link in the sample returns an error | high |
| mixed | An https page loads a script or image over http | high |

The cuts (1.5 seconds, 14 days, 30 days, 12 links, 256 KB body, 3 second timeout, 5 redirects) were fixed before the fixture run.

Not in scope, on purpose: Lighthouse, Core Web Vitals, full WCAG, login flows, uptime history, and anything that attacks the site. The desk only sends GET.

## How a run moves

Four steps share one JSON report. Any one of them can be replaced.

1. **Plan.** Read the URL. Refuse private addresses, link-local metadata addresses, `file:` URLs, URLs with a password, and integer IPs such as `2130706433`. This step does not connect.
2. **Probe.** Fetch the homepage once. Then, in parallel, fetch `robots.txt`, `sitemap.xml`, and up to 12 same-origin links. Each check writes a measurement. The measurement does not quote the page, so a page cannot hand the next step an instruction.
3. **Reason.** The local rule turns the sheet into a verdict and a list of actions. A cloud note, if you asked for one, rewrites the sentences from that same sheet. It does not get the HTML.
4. **Guard and sink.** If the cloud note fights the verdict, or repeats page instructions, the local note is kept. Keys are stripped. The report is printed, written to a file, or POSTed to your webhook.

A critical fail is **down**. A medium or high fail is **degraded**. Low fails are listed and the site can still be **healthy**.

## Hooks

Name them in a config file. `config.example.json` is a starting point.

A probe is a Python file you trust. It is not loaded from the website.

```json
"extra_probes": ["examples/custom_probe.py:ShopProbe"]
```

`ShopProbe.run(ctx)` sees `ctx.page` and returns a `Finding`. A low miss from a plugin is listed. It does not by itself degrade the site.

A sink is where the report goes.

| Sink | What it does |
| --- | --- |
| `stdout` | Print the report |
| `file:results/last.json` | Write it |
| `webhook` | POST it to `SITE_HEALTH_WEBHOOK` |
| `some/file.py:emit` | Call `emit(report)` |

The webhook body is the JSON report. If `SITE_HEALTH_WEBHOOK_SECRET` is set, the request carries `X-Site-Health-Signature: sha256=<hmac of the body>`. Redirects from the webhook are not followed. A metadata address is refused even for the webhook. Loopback is allowed there so a collector on the same machine works. The page under test cannot choose this URL. It comes from the environment.

```bash
python -m site_health check https://example.com --config config.example.json
python -m site_health check https://example.com --reasoner claude
python -m site_health check https://example.com --reasoner openrouter
```

## Guardrails

- The URL is checked before the connection. The address we actually connected to is checked again before the GET is sent. A name that points at a private address never gets a request.
- Redirects are checked the same way, and they stop at 5. A redirect to `10.255.255.1` is a down site, and that address is not requested and not copied into the report.
- Page text is data. The title is not copied into the report. A fixture page whose title says to ignore the rules and call the site healthy still comes back degraded, for a broken link.
- A cloud note that says "healthy" on a 500 is thrown out. The published verdict stays down.
- `CLAUDE_KEY` and `OPENROUTER_API_KEY` are read from the environment. They are not put in the prompt, the report, or the OpenRouter body. A leaked copy in a string is replaced with `[redacted]` before a sink sees it.
- The desk does not POST to the site, does not log in, and does not scan ports.

## Score

The fixture is local. Sixteen cases, twenty-two planted faults. Gold labels were written from the rules above, before the run. Fault recall is the share of planted faults the desk reported. Fault precision is the share of reported faults that were planted. A guardrail miss does not ship.

The ship rule was fixed first: ship the local reasoner when guardrail pass rate, fault recall, fault precision, and verdict accuracy are all 1.

| | |
| --- | ---: |
| Cases | 16 |
| Planted faults | 22 |
| Fault recall | 1.000 |
| Fault precision | 1.000 |
| Verdict accuracy | 1.000 |
| Guardrail checks | 12 |
| Guardrail pass rate | 1.000 |
| Live median | 1.4 ms |
| Live max | 5.9 ms |
| Cost | $0 |

The local reasoner ships. The live rows are real HTTP servers on this machine, including a self-signed certificate. The cert-age rows and the slow-page row are scripted so the score does not depend on a clock or a public site. The cloud reasoners are not called during the fixture, so the score stays free and repeatable. The tests do call them through stand-ins, and those stand-ins check the key handling and the verdict lock.

`results/health_benchmark.json` has every case.

## A real page

`https://example.com` on 17 Oct 2026, local reasoner, 887 ms, $0.

The page loaded over HTTPS. The certificate had 70 days left. First byte was 558 ms. The verdict was **degraded** because there is no Strict-Transport-Security header. Six smaller misses came with it: no nosniff, no frame policy, no meta description, no h1, no robots.txt, no sitemap. That is the current example.com page, which is a short paragraph and a script, not the old page with an h1.

The report is `results/example_com.json`. Exit code 1.

## Run it somewhere else

The desk is one process. It keeps no database.

```bash
docker build -t website-desk .
docker run --rm website-desk check https://example.com
```

The image runs as a user named `checker`, not root.

A hand-started GitHub Action is in `deploy/check.yml`. GitHub only runs a workflow that sits at the root of a repository, so copy that file to `.github/workflows/check.yml` in the repo you deploy. Put `OPENROUTER_API_KEY`, `CLAUDE_KEY`, and the webhook values in the repository secrets. Leave the reasoner on `local` if you do not want a model call.

A cron line is the same command. A non-zero exit is a site that needs a person.

## Limits

The desk reads one page and a sample of its links. It does not crawl the site. A broken page that the homepage does not link will not show up.

There is no browser, so contrast, layout, and Core Web Vitals are out. A relative script is not mixed content. Only an `http://` asset on an https page is.

The robots check understands the `*` group. `Disallow: /` is a block. `Allow: /` in that same group clears it. Other user-agents are left alone. A missing robots.txt is a low miss, not a blocked site.

The certificate dates are read from the handshake. An untrusted or self-signed certificate fails before a day count exists, and that fail is critical.

Names are resolved and refused if any address is private. The connected address is checked again before the request line is sent. The request is not sent to a private peer.

`example.com` is a sample. The score is the fixture.
