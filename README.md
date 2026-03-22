# AI Visibility Tracker

Local-first MVP for measuring how often a client brand appears in AI answers versus competitors, with raw response storage and an auditable dashboard.

## What This Tool Does

This project runs a fixed prompt set against an LLM, stores every response locally, parses mentions and citations, and shows the results in a simple dashboard.

It is built to answer a practical question:

"If we ask the same discovery-style prompts repeatedly, how visible is the client brand in AI answers compared with competitors?"

## Why It Was Built

AI visibility is increasingly relevant for SEO, brand monitoring, and competitive analysis, but many teams still lack a lightweight way to measure it repeatably.

This MVP was built as a practical proof of approach:
- define a fixed prompt set
- run it repeatedly over time
- store raw outputs for auditability
- normalize citations and mentions
- calculate simple KPIs
- review the results in a local dashboard

## Short Workflow

1. A fixed prompt set is stored in `prompts.csv`.
2. `run_tracker.py` sends each prompt to the configured OpenAI model.
3. Each response is stored in local SQLite with run metadata and raw JSON.
4. Lightweight parsing normalizes URLs/domains and checks brand mentions.
5. KPI rates are calculated from the stored rows.
6. `app.py` displays trends, category comparisons, summary KPIs, and answer-level drilldown.

## What This MVP Demonstrates

- A practical local-first MVP for AI visibility tracking
- An auditable workflow with raw responses and parser reasoning preserved
- An intentionally simple implementation that is easy to inspect
- A demo designed to prove the approach, not pretend to be a finished enterprise platform

## Project Structure

- `prompts.csv` - fixed prompt set with `id`, `category`, and `prompt`
- `config.py` - model, client, competitor, and local path configuration
- `run_tracker.py` - tracker script that calls the API, parses responses, and writes to SQLite
- `app.py` - Streamlit dashboard for KPI review and drilldown
- `requirements.txt` - Python dependencies
- `.env.example` - example local environment file for the API key
- `results.db` - local SQLite database generated after tracker runs

## Install

### PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Then edit `.env` locally and add your key:

```env
OPENAI_API_KEY=your_api_key_here
```

You can also set the key as an environment variable instead of using `.env`.

## Run Tracker

Single run:

```powershell
python run_tracker.py
```

Multiple repeated runs for quick trend data:

```powershell
python run_tracker.py --repeat-runs 3 --sleep-seconds 2
```

Each run gets its own `run_ts`, so the dashboard can plot trend-over-time comparisons.

## Run Dashboard

```powershell
streamlit run app.py
```

## Main KPIs

- **Visibility Rate**: percent of answers where the client is mentioned
- **Citation Rate**: percent of answers where the client domain is cited
- **Competitor Visibility Rate**: percent of answers where at least one competitor is mentioned
- **Competitor Citation Rate**: percent of answers where at least one competitor domain is cited
- **Share of Voice**: client mentions divided by total client + competitor mentions
- **Citation Share**: client citations divided by total client + competitor citations

Notes:
- Mention detection is simple rule-based term matching.
- Citation detection is based on extracted URLs/domains and domain normalization.

## Dashboard Views

- KPI cards for the currently filtered dataset
- Trend-over-time chart across saved runs
- Category comparison chart and table
- Client vs competitor summary comparison
- Full results table with parser outputs
- Answer drilldown with raw response JSON and parsing notes

## Known Limitations

- This is a local-first MVP, not a production system.
- It uses one provider first: OpenAI only.
- Mention detection is rule-based and can miss nuance or over-match simple terms.
- Citation detection depends on URLs/domains present in the response text.
- Runs are manual; there is no scheduler, queue, or background worker.
- SQLite is fine for a demo, but not for a multi-user production workflow.
- Entity matching across variants, aliases, and multilingual phrasing is still basic.

## Suggested Production Next Steps

- Add scheduled runs and monitoring
- Add multi-provider support
- Improve entity matching and brand normalization
- Add stronger validation and QA around parser behavior
- Add richer historical comparisons and alerting
- Move from local SQLite to a more durable application data layer

## Keep The Framing Honest

This repository is meant to show a believable MVP:
- local-first
- auditable
- intentionally simple
- one-provider-first

It demonstrates the end-to-end workflow clearly, while leaving obvious production next steps such as scheduling, multi-provider support, and stronger entity matching for a later phase.
