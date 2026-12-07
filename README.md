# BulkDL

Browser-assisted batch download automation for lawful local workflows.

**Status:** local-only, unfinished engineering prototype. No hosted demo, production service, CI pipeline or durable job store is included. This is a proprietary snapshot; no open-source licence is granted.

## What it does

- Extracts user-supplied links from supported text and paste sources.
- Uses browser automation to resolve supported hosting pages into downloadable URLs.
- Downloads concurrently with `aria2c`, with an `httpx` fallback.
- Handles resume metadata and selected invalid-range responses.
- Provides a CLI plus a local FastAPI/WebSocket dashboard with per-job progress counters.

Use the software only for content you own or are authorised to download. Respect source licences, robots rules, access controls and applicable terms of service. The project does not include instructions for bypassing paywalls, authentication or other access restrictions.

## Architecture

- **Python / asyncio** — orchestration and bounded concurrency
- **Playwright / Chromium** — deterministic browser-assisted resolution
- **aria2c / httpx** — transfer handling and fallback
- **FastAPI / WebSockets** — local dashboard and job status
- **Click / Rich** — CLI and progress output

## Local setup

Requirements: Python 3.10+, Node.js 20+, Playwright Chromium and optionally `aria2c`.

```bash
python3 -m pip install -e .
playwright install chromium
```

Optional configuration:

- `BULKDL_PYTHON` — Python executable (`python` on Windows, `python3` elsewhere)
- `BULKDL_HOST` — dashboard bind address, default `127.0.0.1`
- `BULKDL_PORT` — dashboard port, default `2323`

Start the dashboard:

```bash
npm run dev
# or
python3 -m uvicorn dashboard.main:app --host 127.0.0.1 --port 2323
```

Open `http://127.0.0.1:2323/`. Do not expose the unauthenticated dashboard to a network.

## Contribution boundary

This was a pre-existing local/public BulkDL codebase. Session-specific work included HTMX resolver support, download-failure diagnosis and fallback implementation, launcher correction, preview tooling and verification harnesses. Third-party frameworks and libraries remain third-party components.

## Verification and limitations

- A supplied resolver scenario completed **12/12** links, with a sampled direct URL returning HTTP 200.
- A dashboard verification completed **12 resolutions and 12 deliberately stubbed downloads** with zero failures.
- A later real job resolved **22/22 links** and reproduced invalid HTTP range responses.
- Full end-to-end fallback recovery was not verified, and no committed automated suite or production reliability claim is made.

Runtime files, direct URLs, private pastes, downloaded content and verification scripts containing private links are excluded from this repository.
