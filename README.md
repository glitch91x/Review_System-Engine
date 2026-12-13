# review-agent

[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

A CLI research agent that turns any product name or buyer query into a source-cited verdict. Instead of blindly summarizing snippets, `review-agent` infers buyer priorities, searches the web via Brave Search or SerpAPI, downloads and cleans full review pages, analyzes each source individually for pros, cons, sentiment, and sponsorship/affiliate signals, and synthesizes a strictly grounded final verdict out of 10.

## Key Features

- **Buyer-Intent Parsing:** Extracts canonical product name, category, and category-specific focus areas using Claude ([`query.py`](src/review_agent/query.py)).
- **Swappable Search Backends:** Supports Brave Search API (default) and SerpAPI behind a unified `SearchProvider` interface ([`search/`](src/review_agent/search/)).
- **Resilient Page Acquisition:** Downloads candidate pages with browser headers, timeouts, and retries ([`fetch.py`](src/review_agent/fetch.py)), extracts readable article text via `trafilatura` ([`extract.py`](src/review_agent/extract.py)), and skips paywalled, blocked, or low-content pages automatically.
- **Sponsorship & Affiliate Flagging:** Instructs Claude to rely strictly on extracted source text and flag affiliate disclaimers, free review units, or paid placements ([`analyze.py`](src/review_agent/analyze.py)).
- **Grounded, Cited Verdict:** Enforces Pydantic-validated JSON with automatic repair retries ([`llm.py`](src/review_agent/llm.py)) and validates that every pro, con, and buy/skip claim cites real numbered sources ([`synthesize.py`](src/review_agent/synthesize.py)).
- **Disk Cache:** Caches query intent, search results, fetched HTML, per-source analyses, and final verdicts by SHA-256 hash to save API cost ([`cache.py`](src/review_agent/cache.py)).

## Architecture

```text
  User Query ("Sony WH-1000XM5")
         |
         v
  +--------------+
  |   cli.py     |  <-- review.py launcher / review-agent entrypoint
  +--------------+
         |
         v
  +--------------+     +--------------------------------------------+
  |  pipeline.py | <-> | cache.py (SHA-256 JSON disk cache)         |
  +--------------+     +--------------------------------------------+
     |       |
     |       +--> 1. query.py (Claude) --------> ProductQuery
     |
     |       +--> 2. SourceCollector(s)
     |               |
     |               +-- WebSourceCollector:
     |               |     search/ (Brave | SerpAPI)
     |               |       -> fetch.py (timeout, UA, retries)
     |               |       -> extract.py (trafilatura + word trim)
     |               |
     |               +-- [Future] YouTubeSourceCollector / Extension
     |
     |       +--> 3. analyze.py (Claude per source, sponsorship check)
     |               -> list[SourceAnalysis]
     |
     +----------> 4. synthesize.py (Claude grounded verdict + citations)
                     -> FinalReview (score, pros, cons, buy/skip, [1..N])
```

## Setup

### 1. Create and activate a virtual environment (Python 3.11+)

Windows (PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

macOS / Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
pip install -e .
```

### 3. Configure API keys

Copy `.env.example` to `.env` and fill in your keys:

```powershell
Copy-Item .env.example .env
```

```bash
cp .env.example .env
```

You need `ANTHROPIC_API_KEY` plus either `BRAVE_API_KEY` (default) or `SERPAPI_API_KEY` (when `SEARCH_PROVIDER=serpapi`). If required keys are missing, the CLI exits cleanly and lists the exact variables to set.

## Usage

### CLI Examples

Basic product lookup:

```bash
python review.py "Sony WH-1000XM5"
```

Choose a search provider and source limit:

```bash
python review.py "Keychron Q1 Pro" --provider serpapi --max-sources 3
```

Output structured JSON for downstream scripts:

```bash
python review.py "Kindle Paperwhite" --json
```

Bypass disk cache and print progress logs to stderr:

```bash
python review.py "Sony WH-1000XM5" --no-cache -v
```

Use the installed console script after `pip install -e .`:

```bash
review-agent "Sony WH-1000XM5"
```

### CLI Flags

| Flag | Description |
| --- | --- |
| `query` | Product name or natural-language buyer query (positional). |
| `--max-sources N` | Maximum number of usable review sources to analyze (overrides `MAX_SOURCES`). |
| `--provider {brave,serpapi}` | Search API backend to use (overrides `SEARCH_PROVIDER`). |
| `--json` | Emit the `FinalReview` Pydantic model as formatted JSON. |
| `--no-cache` | Bypass reading/writing the disk cache for the current run. |
| `-v`, `--verbose` | Enable `INFO`-level pipeline progress logs on stderr. |

### Example Terminal Output

```text
========================================================================
Sony WH-1000XM5 (wireless noise-canceling headphones)
Verdict Score: 8.8 / 10
========================================================================

Summary:
  Class-leading active noise cancellation and comfortable lightweight fit,
  held back slightly by non-folding hinges and a premium price tag.

Top Pros:
  - Industry-leading active noise cancellation for travel and offices [1, 2]
  - Clear voice-call microphone performance in windy environments [2]

Top Cons:
  - Ear cups do not fold flat into a compact footprint [1, 3]
  - High retail price compared to previous generation [2]

Who Should Buy:
  - Frequent flyers and commuters prioritizing maximum noise isolation [1, 2]

Who Should Skip:
  - Buyers needing ultra-compact pocketable headphones [1, 3]

Caveats:
  - Source 3 includes affiliate shopping links.

Sources:
  [1] SoundGuys Review (positive)
      https://example.com/soundguys-xm5
  [2] RTINGS Measurements (positive)
      https://example.com/rtings-xm5
  [3] TechBlog Hands-On (mixed) [SPONSORED/AFFILIATE]
      https://example.com/techblog-xm5
========================================================================
```

## Configuration

| Variable | Default | Required | Description |
| --- | --- | --- | --- |
| `ANTHROPIC_API_KEY` | _(none)_ | Yes | Anthropic API key for Claude calls. |
| `CLAUDE_MODEL` | `claude-sonnet-5-5` | No | Claude model ID used for query, analysis, and synthesis. |
| `SEARCH_PROVIDER` | `brave` | No | Search backend: `brave` or `serpapi`. |
| `BRAVE_API_KEY` | _(none)_ | When `SEARCH_PROVIDER=brave` | Brave Web Search API subscription key. |
| `SERPAPI_API_KEY` | _(none)_ | When `SEARCH_PROVIDER=serpapi` | SerpAPI key for Google organic search results. |
| `MAX_SOURCES` | `5` | No | Target maximum number of extracted review sources (`>= 1`). |
| `MAX_WORDS_PER_SOURCE` | `1500` | No | Word cap applied to each extracted article (`>= 50`). |
| `CACHE_DIR` | `.cache` | No | Directory for hash-keyed JSON disk cache entries. |

## Project Structure

```text
review-agent/
├── review.py                  # Thin CLI launcher
├── pyproject.toml             # Package metadata, dependencies, pytest config
├── requirements.txt           # Pinned dependency versions
├── .env.example               # Template environment configuration
├── src/review_agent/
│   ├── config.py              # Env loading & API key validation
│   ├── schemas.py             # Pydantic models (ProductQuery, SourceAnalysis, FinalReview)
│   ├── search/                # SearchProvider interface, Brave, SerpAPI, factory
│   ├── fetch.py               # HTTP fetcher (headers, timeouts, retries)
│   ├── extract.py             # Trafilatura text extraction & word trimming
│   ├── llm.py                 # Claude wrapper with JSON schema validation & retries
│   ├── query.py               # Product intent extraction
│   ├── analyze.py             # Per-source analysis & sponsorship detection
│   ├── synthesize.py          # Grounded verdict & citation validation
│   ├── cache.py               # SHA-256 disk cache
│   ├── pipeline.py            # SourceCollector protocol & pipeline orchestration
│   └── cli.py                 # Argparse CLI & terminal formatter
└── tests/                     # Offline pytest unit tests (mocked HTTP & LLM)
```

## Extending with New Source Types

`run_review_pipeline` accepts any sequence of objects implementing the `SourceCollector` protocol in [`src/review_agent/pipeline.py`](src/review_agent/pipeline.py):

```python
class YouTubeSourceCollector:
    source_type = "youtube"

    def collect(self, product_query, max_sources: int, *, start_index: int = 1):
        # Fetch transcripts and return (list[SourceContent], candidate_count)
        ...
```

Because `analyze_source` and `synthesize_review` operate on `SourceContent`, new mediums plug directly into the pipeline without changing analysis or synthesis logic.

## Running Tests

```bash
pytest -v
```

All unit tests mock HTTP calls and Anthropic SDK responses so the full suite runs offline without API keys.

## Limitations

- **Paywalls and JS-rendered sites:** Pages returning HTTP 401/403/451 or relying purely on client-side rendering without readable static HTML are skipped automatically.
- **Search ranking dependence:** Verdict quality reflects the top results returned by Brave Search or SerpAPI for the generated query.
- **Per-source word truncation:** Long reviews are trimmed to `MAX_WORDS_PER_SOURCE` words to control LLM token cost, which can omit late-article details.
- **Sponsorship heuristics:** Sponsored or affiliate-heavy signals are inferred from visible page text; undisclosed sponsorships cannot be detected reliably.

## Roadmap

- **YouTube transcripts:** Add a `YouTubeSourceCollector` implementing `SourceCollector` to analyze video review transcripts alongside written articles.
- **FastAPI endpoint:** Expose `run_review_pipeline` over HTTP with streaming progress events and JSON responses.
- **Chrome extension:** Capture the active product page or open review tabs directly from the browser and send them to the backend service.

## License

[MIT](LICENSE)
