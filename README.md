# review-agent

A CLI tool that researches product reviews across the web, analyzes individual sources with Claude, and synthesizes a cited buyer's verdict.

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

### 3. Configure environment variables

Copy `.env.example` to `.env` and fill in your API keys before running the tool.
