# Clara Answers — Automation Pipeline

> Demo Call → Retell Agent Draft → Onboarding Updates → Agent v2

A zero-cost, reproducible automation pipeline that converts raw call transcripts into production-ready Retell AI voice agent configurations — with full versioning, changelog tracking, and batch processing.

---

## Architecture & Data Flow

```
Demo Transcript (.txt)
        │
        ▼
  [Pipeline A]
        │
        ├─ extractor.py    ──→  Account Memo JSON (v1)
        ├─ agent_generator.py ──→  Agent Spec JSON (v1)
        └─ storage.py      ──→  outputs/accounts/<id>/v1/

Onboarding Transcript (.txt) + Account ID
        │
        ▼
  [Pipeline B]
        │
        ├─ extractor.py    ──→  Onboarding Memo (delta)
        ├─ versioning.py   ──→  v2 Memo (smart merge)
        ├─ agent_generator.py ──→  Agent Spec JSON (v2)
        └─ storage.py      ──→  outputs/accounts/<id>/v2/
                                outputs/accounts/<id>/changelog.json
                                outputs/accounts/<id>/changelog.md
```

### Key Design Decisions

| Decision | Rationale |
|---|---|
| **Groq free tier (Llama-3.1-8b-instant)** | Zero-cost LLM API with 30 req/min — no card required |
| **Rule-based fallback** | Works offline, zero API calls, 100% reproducible |
| **Smart merge (not overwrite)** | Onboarding data wins, but empty values never erase confirmed data |
| **Local JSON file storage** | Git-trackable, zero infrastructure, fully auditable |
| **GitHub Issues as task tracker** | Free, no extra setup, integrates with repo |
| **n8n via Docker** | Free, self-hosted orchestration with visual workflow |

---

## Quick Start (Python scripts — no Docker required)

### 1. Clone and install

```bash
git clone https://github.com/youruser/clara-answers-pipeline
cd clara-answers-pipeline
pip install requests  # only external dependency
```

### 2. Set up environment (optional but recommended)

```bash
cp .env.example .env
# Edit .env and add your GROQ_API_KEY (free at console.groq.com)
export $(cat .env | xargs)
```

Without `GROQ_API_KEY`, the pipeline uses **rule-based extraction** (still fully functional).

### 3. Run Pipeline A (single demo transcript)

```bash
python scripts/pipeline_a.py --transcript data/transcripts/demo/my_demo.txt
```

### 4. Run Pipeline B (single onboarding transcript)

```bash
python scripts/pipeline_b.py \
  --transcript data/transcripts/onboarding/my_onboarding.txt \
  --account-id ACC-my-company-XXXXXX
```

### 5. Run full batch (all 10 files)

```bash
python scripts/batch_run.py \
  --demo-dir data/transcripts/demo \
  --onboarding-dir data/transcripts/onboarding
```

---

## n8n Setup (Visual Orchestration)

### Start n8n locally

```bash
cp .env.example .env  # fill in credentials
docker compose up -d
```

Open http://localhost:5678, log in (admin / changeme by default).

### Import the workflow

1. Settings → Import Workflow
2. Upload `workflows/n8n_pipeline.json`
3. Add credentials:
   - **Groq API Key** → Header Auth: `Authorization: Bearer <key>`
   - **GitHub Token** → Header Auth: `Authorization: token <token>`
4. Set environment variables in `.env`:
   ```
   GITHUB_REPO=youruser/clara-answers-pipeline
   GITHUB_TOKEN=ghp_...
   GROQ_API_KEY=gsk_...
   ```
5. Activate both webhooks

### Trigger via HTTP

```bash
# Pipeline A
curl -X POST http://localhost:5678/webhook/demo-transcript \
  -H "Content-Type: application/json" \
  -d '{"transcript_text": "<paste transcript here>"}'

# Pipeline B
curl -X POST http://localhost:5678/webhook/onboarding-transcript \
  -H "Content-Type: application/json" \
  -d '{"transcript_text": "<paste>", "account_id": "ACC-xxx-XXXXXX"}'
```

---

## Plugging in the Dataset

### Expected file structure

```
data/
└── transcripts/
    ├── demo/
    │   ├── company_a_demo.txt
    │   ├── company_b_demo.txt
    │   └── ...
    └── onboarding/
        ├── company_a_onboarding.txt
        ├── company_b_onboarding.txt
        └── ...
```

### Naming convention for auto-matching

Pipeline B auto-matches onboarding files to account IDs using the filename.
For best results, name files consistently:

```
demo:        apex_fire_demo.txt
onboarding:  apex_fire_onboarding.txt
```

The matcher looks for overlapping words (≥2) between the filename and account ID slug.
If auto-match fails, pass `--account-id` explicitly.

### Onboarding via form (alternative to transcript)

```bash
python scripts/pipeline_b.py \
  --form data/onboarding_form_acme.json \
  --account-id ACC-acme-fire-XXXXXX
```

The form JSON must match the Account Memo schema fields (see `templates/account_memo_schema.json`).

---

## Output Structure

```
outputs/
├── run_log.jsonl                         # Append-only run log
├── batch_report.json                     # Latest batch summary
└── accounts/
    └── ACC-apex-fire-protection-8317EC/
        ├── v1/
        │   ├── account_memo.json         # Demo-derived memo
        │   └── agent_spec.json           # Retell agent spec v1
        ├── v2/
        │   ├── account_memo.json         # Onboarding-confirmed memo
        │   └── agent_spec.json           # Retell agent spec v2
        ├── changelog.json                # Structured diff
        └── changelog.md                  # Human-readable diff
```

---

## Retell: Manual Import Instructions

If you cannot call Retell APIs programmatically on the free tier:

1. Log into [app.retell.ai](https://app.retell.ai)
2. Create a new agent
3. Open `outputs/accounts/<id>/v2/agent_spec.json`
4. Copy the `system_prompt` field → paste into Retell's **System Prompt** box
5. Configure voice from `voice_config.voice_name`
6. Set LLM model from `llm_config.model`
7. Add phone number and configure call transfer tool:
   - Target: `key_variables.emergency_primary_phone`
   - Timeout: `key_variables.transfer_timeout_seconds`
8. Test with a simulated call before going live

---

## Environment Variables

| Variable | Required | Description |
|---|---|---|
| `GROQ_API_KEY` | Optional | Free at console.groq.com. Without it, rule-based extraction is used. |
| `GITHUB_TOKEN` | Optional | For n8n storage. Free. Create at github.com/settings/tokens |
| `GITHUB_REPO` | Optional | `username/repo-name` for GitHub storage |
| `N8N_USER` | n8n only | Basic auth username (default: admin) |
| `N8N_PASSWORD` | n8n only | Basic auth password (default: changeme) |
| `OUTPUTS_DIR` | Optional | Override outputs directory (default: `outputs/accounts`) |

---

## LLM: Zero-Cost Strategy

This pipeline offers two extraction modes:

### Mode 1: Groq API (recommended)
- Model: `llama-3.1-8b-instant`
- Cost: **Free** (30 requests/minute on free tier)
- Sign up: [console.groq.com](https://console.groq.com) — no credit card required
- Best for: accurate extraction from messy, conversational transcripts

### Mode 2: Rule-based fallback (default if no API key)
- Cost: **$0, no API**
- Best for: offline use, CI/CD, fully reproducible demos
- Accuracy: good for structured transcripts, may miss nuanced routing logic

The pipeline auto-selects: if `GROQ_API_KEY` is set, it uses Groq. Otherwise rule-based.

---

## Known Limitations

1. **Rule-based extraction** misses complex routing logic expressed conversationally. For production, Groq LLM extraction is strongly recommended.

2. **Auto-matching** (Pipeline B) works best when demo and onboarding filenames share ≥2 meaningful words. Always verify matches for ambiguous filenames.

3. **Company name extraction** via rules can occasionally capture context from adjacent lines. Review `company_name` in v1 memos before sharing.

4. **Retell API**: Free-tier Retell may not support programmatic agent creation. The pipeline produces a spec JSON that can be imported manually (see above).

5. **n8n storage nodes**: The provided GitHub storage nodes require a public repo or a repo token with write access. Local Python scripts work without any of this.

---

## What I'd Improve in Production

| Area | Improvement |
|---|---|
| **LLM** | Use Claude claude-sonnet-4-20250514 with structured output schema validation |
| **Storage** | Supabase for real-time queryability + row-level security |
| **Task tracking** | Asana API for proper project management integration |
| **Transcription** | Whisper local or AssemblyAI free tier for audio-first workflow |
| **Conflict detection** | Flag semantic conflicts (e.g. hours changed from 8AM to 7:30AM) with human review queue |
| **Testing** | Property-based tests on extractor + golden dataset for regression |
| **Observability** | Structured logging to Supabase or Loki for searchable run history |
| **Diff viewer** | React UI showing v1↔v2 diff with field-level annotations |

---

## File Structure

```
.
├── README.md
├── docker-compose.yml
├── .env.example
├── workflows/
│   └── n8n_pipeline.json
├── scripts/
│   ├── extractor.py          # LLM + rule-based extraction
│   ├── agent_generator.py    # Retell agent spec generation
│   ├── versioning.py         # Diff, patch, changelog
│   ├── storage.py            # File I/O, account ID
│   ├── pipeline_a.py         # Demo → v1
│   ├── pipeline_b.py         # Onboarding → v2
│   └── batch_run.py          # Full 10-file batch
├── templates/
│   ├── account_memo_schema.json
│   └── onboarding_form_template.json
├── data/
│   └── transcripts/
│       ├── demo/             # Place 5 demo transcripts here
│       └── onboarding/       # Place 5 onboarding transcripts here
└── outputs/
    └── accounts/             # Generated per-account outputs
```
