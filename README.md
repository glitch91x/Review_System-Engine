# review-agent

A CLI tool that turns a product name into a cited buyer's verdict. It extracts buyer intent with Claude, searches the web via Brave Search or SerpAPI, downloads and extracts readable review text, analyzes each source individually (including sponsorship/affiliate signals), and synthesizes a grounded score out of 10 with numbered source citations.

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

The `SourceCollector` protocol in `src/review_agent/pipeline.py` decouples source acquisition from `analyze.py` and `synthesize.py`, so new source mediums can be added without rewriting the analysis or synthesis stages.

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

Copy `.env.example` to `.env` and add your keys:

```bash
cp .env.example .env
```

Required keys depend on your active search provider (`ANTHROPIC_API_KEY` plus either `BRAVE_API_KEY` or `SERPAPI_API_KEY`).

## Usage Examples

Basic review lookup:

```bash
python review.py "Sony WH-1000XM5"
```

Use SerpAPI and limit to 3 usable sources:

```bash
python review.py "Keychron Q1 Pro" --provider serpapi --max-sources 3
```

Emit structured JSON (e.g. for scripting):

```bash
python review.py "Kindle Paperwhite" --json
```

Bypass disk cache and enable verbose progress logging:

```bash
python review.py "Sony WH-1000XM5" --no-cache -v
```

Once installed in editable mode, you can also invoke `review-agent` directly:

```bash
review-agent "Sony WH-1000XM5"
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

## Running Tests

```bash
pytest
```

All unit tests mock HTTP requests and Claude SDK calls so they run offline without API keys.

## Limitations

- **Paywalls and JS-rendered sites:** Pages returning HTTP 401/403/451 or relying purely on client-side rendering without readable static HTML are skipped automatically.
- **Search ranking dependence:** Verdict quality reflects the top results returned by Brave Search or SerpAPI for the generated query.
- **Per-source word truncation:** Long reviews are trimmed to `MAX_WORDS_PER_SOURCE` words to control LLM token cost, which can omit late-article details.
- **Sponsorship heuristics:** Sponsored or affiliate-heavy signals are inferred from visible page text; undisclosed sponsorships cannot be detected reliably.

## Roadmap

- **YouTube transcripts:** Add a `YouTubeSourceCollector` implementing `SourceCollector` to fetch video transcripts alongside web articles.
- **FastAPI endpoint:** Expose `run_review_pipeline` over HTTP with streaming progress events and JSON responses.
- **Chrome extension:** Capture the active product page or open review tabs directly from the browser and send them to the backend service.
