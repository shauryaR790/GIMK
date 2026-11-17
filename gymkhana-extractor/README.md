# Gymkhana Membership Register Extractor

Local-only pipeline: PDF photographs → preprocess → OpenAI Vision → SQLite → review dashboard → CSV/Excel.

**Source PDF is never uploaded to Cursor cloud or GitHub.** Keep it under `input/` (gitignored).

## PDF found on this machine

- Path: `input/THE PDF.pdf` (hard-linked as `input/membership-register.pdf`)
- Size: ~2.58 GB
- Pages: **757**
- Each page: embedded JPEG photo (~3000×4000; some landscape)

## Quick start

```bash
cd gymkhana-extractor
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
# add OPENAI_API_KEY only when ready for paid Vision

# free: estimate cost
python scripts/run_job.py --estimate-only --start 1 --end 10

# free: preprocess only (no OpenAI)
python scripts/run_job.py --mode preprocess --start 1 --end 10

# paid Vision (requires your approval + CONFIRM_PAID=1)
set CONFIRM_PAID=1
python scripts/run_job.py --mode full --start 1 --end 10
```

API + UI:

```bash
uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8791
cd frontend && npm install && npm run dev
```

Open http://127.0.0.1:5174

## Cost estimate (approx.)

Uses `EST_*` rates in `.env` for **gpt-4o** Vision (image resized to max edge 1600):

| Scope | Est. USD |
|------|----------|
| 10 pages | see Overview / `--estimate-only` |
| 50 pages | see Overview |
| 757 pages (full) | see Overview |

No paid calls run until you set `CONFIRM_PAID=1` after approving.
