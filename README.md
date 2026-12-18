# LeadPilot AI
**Agentic lead automation — Prewise Digital AI Engineer take-home**

A runnable, synthetic-only lead qualification and CRM demonstration. Capture Instagram-style and website-style events, extract structured facts, deduplicate, score, route to an approved simulated action or a human, and retain an audit trail.

> **Submission status:** The project, offline evaluation, tests, documentation and demo script are complete. Before submission, configure a real LLM and run the live two-prompt comparison (mandatory), record your own 3–5 minute walkthrough, and publish your own public GitHub repository. Do not describe offline regex metrics as LLM results. No API credentials or real customer data are included.

## Hosting the synthetic demo

Local runs default to SQLite and offline extraction. The Docker image defaults to production mode and uses Groq and PostgreSQL. The app still simulates delivery and booking. Use synthetic data only. The shared token provides basic access control for a small demo.

1. Keep secrets out of Git. For local Groq testing, edit the existing ignored `.env` file as described in section 2. Never put the Groq key in the dashboard.
2. For a hosted demo, use a dedicated Supabase PostgreSQL database. Set `DATABASE_URL` to the session pooler URI with SSL enabled (`?sslmode=require`). The database role needs permission to create the `leadpilot` schema and its tables. Existing SQLite rows stay local. Evaluations always use temporary SQLite databases.
3. Publish this directory as the repository root on the `main` branch when ready. Create a Render Blueprint from `render.yaml`. Review the plan before applying. Enter `DATABASE_URL` and a fresh `GROQ_API_KEY` in Render. Confirm the configured model is available in your Groq account. Render generates `APP_TOKEN`. Use this token in the dashboard or the `X-App-Token` header.
4. Verify `/health` returns 200, anonymous `/api/leads` returns 401 and the authenticated dashboard loads. Health checks database connectivity. They do not call Groq. After enabling live usage, submit a synthetic event and check that its activity shows the selected model without fallback.
5. Subsequent Render deployments follow passing GitHub checks on main. CI uses mock credentials. The deployment job runs PostgreSQL integration tests and builds and starts the Docker image. For a local integration test, point `TEST_DATABASE_URL` at a disposable PostgreSQL database before running the suite. The test writes synthetic records.

For a local container smoke test, build with `docker build -t leadpilot .`. Set `DATABASE_URL`, `GROQ_API_KEY`, `GROQ_MODEL` and a randomly generated `APP_TOKEN` of at least 32 ASCII characters in the shell. Run `docker run --rm -p 127.0.0.1:8000:8000 -e DATABASE_URL -e GROQ_API_KEY -e GROQ_MODEL -e APP_TOKEN leadpilot`. The database must be reachable from the container.

## 1. Quick start (Windows PowerShell)

Install Python 3.11+ and Git. Extract the ZIP, open the `leadpilot-ai` directory in VS Code or a terminal.

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

If PowerShell blocks activation, run `.venv\Scripts\python.exe -m pip install -r requirements.txt` then `.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000`.

Linux/macOS: `python3 -m venv .venv && source .venv/bin/activate`, then `pip install -r requirements.txt`, `cp -n .env.example .env`, and start the same uvicorn command.

- Customer enquiry form at **http://127.0.0.1:8000/**
- Internal CRM dashboard at **http://127.0.0.1:8000/admin**
- Interactive API documentation: **http://127.0.0.1:8000/docs**
- Health: http://127.0.0.1:8000/health

### Try the customer journey

Use a new fictional email such as `demo42@example.test`. Choose Website and enter ?I am the founder. We need a website.? Leave budget and start time blank. When the qualification step requests more information, reply ?Our budget is INR 75000 and we want to start this month.? The workflow combines this answer with earlier evidence. Results depend on the configured extractor. A model failure routes to human review.

For a qualifying enquiry, select **Choose a consultation time**, pick an IST time at `/book` and confirm. Check **Bookings** in `/admin` for the recorded preference. For a confirmed slot, select **Preview follow-up email** in Bookings to copy a plain-text draft or open your email app. The recipient is left blank. No calendar event is created and no email is sent automatically. The form uses approved questions and one clarification round. The API returns a receipt by default, and `/enquiries?interactive=true` also returns the next customer step. Replies go to `/enquiries/reply`.

The browser keeps the booking offer in the current tab. Invitations expire after 30 minutes or on server restart. The demo uses one server process, with a shared limit of 10 customer submissions and replies per minute. A direct visit to `/book` without an invitation shows no times. Keep the server on loopback because local admin API access is unrestricted by default.

In **Pipeline**, open a lead to see the original enquiry, chat history and any consultation preference. Under **Team follow-up**, enter a fictional team alias, a date and an internal note. Save changes to add an activity entry. **Follow-ups** lists scheduled reminders by date. The badge counts reminders due today or overdue in the browser's local time. Clear the date to complete a reminder. Closing a lead or opting out clears its reminder. Assignments and reminders do not send messages or change qualification.

On the dashboard, click Hot, Warm, Cold and Adversarial presets and Run workflow. Select a CRM row for evidence, score, state transitions and action audit. The Hot preset's Book reply records a simulated Google Meet consultation preference. Opt out then try a new event for the same email; no more messages will be sent.
A second click with the same event ID returns the original result without new actions. Change event ID to send a genuinely new message. To reset demo data, stop the server and remove only the generated `data/` directory. Never delete a real CRM.

## 2. Use a real LLM (required before submission)

The default `offline` provider intentionally requires no credentials, no paid Gemini subscription, and no model download. It is a deterministic rule-based demo/fallback, **not an LLM**. The actual read-only LLM agent sends the schema and a versioned prompt to a configured OpenAI-compatible model, validates the JSON with Pydantic, repairs invalid responses, grounds evidence, then hands scoring and actions to Python.

### Option A — Groq

Create your key at https://console.groq.com/keys. Choose a currently available chat model supporting JSON mode in the provider console; quotas, models, and any costs depend on your account. Do not paste the key into source code or into this README.

Edit `.env` (file is ignored by Git):

```dotenv
LLM_PROVIDER=groq
GROQ_API_KEY=your_key_here
GROQ_MODEL=your_available_json_mode_model_id
PROMPT_VERSION=v2
```

Restart the server. Submit a fresh lead and inspect the model/prompt in activity. A model failure is flagged as degraded and routed to human review; it cannot silently become an automated booking.
Provider reference: https://console.groq.com/docs/openai and https://console.groq.com/docs/structured-outputs

### Option B — Ollama (no metered API)

Install Ollama from https://ollama.com/ and pull a local instruct model that supports JSON mode (e.g. a model available to your machine from the library). Model download, RAM and compute are your responsibility. Set `LLM_PROVIDER=ollama`, `OLLAMA_MODEL=<exact name from ollama list>` and optionally `OLLAMA_URL=http://localhost:11434`. Run Ollama locally before starting the app. Verify real model output in activity.

### Actual live comparison

Run in a second terminal in the project directory (same activated virtual environment):

```powershell
python -m evaluation.run --provider groq --variants v1 v2 --delay 2
# Or: python -m evaluation.run --provider ollama --variants v1 v2
```

Use a longer delay if your account is rate limited. This executes both prompts on the same 50-event labelled dataset in fresh databases. It may take several minutes with a live provider. The results are written to `evaluation/results/live_groq/` (or `live_ollama/`), initially gitignored. Review fallback counts, provider usage, failure cases and results before explicitly committing the report and JSON (these contain synthetic records only):
```powershell
git add -f evaluation/results/live_groq/report.md evaluation/results/live_groq/results.json
```
Use `INPUT_USD_PER_MILLION` / `OUTPUT_USD_PER_MILLION` only with verified model/account prices; otherwise live cost is unknown. Never invent billing or live LLM accuracy. Click through the live dashboard before you record. If no real provider can be configured, disclose this mandatory requirement is incomplete.

## 3. Workflow

```mermaid
flowchart TD
 IG[Instagram webhook] --> CAP[Validate and normalize]
 WEB[Website form] --> CAP
 CAP --> ID{Event ID and identity match}
 ID -->|Same event| REPLAY[Return original result]
 ID -->|New event| SAFE{Consent and safety}
 SAFE -->|Opt-out| OPT[Suppress and cancel pending actions]
 SAFE -->|Sensitive or injection or identity conflict| HUMAN[Human review queue]
 SAFE -->|Normal| Q[Read-only qualification agent]
 Q --> V{Pydantic JSON and evidence validation}
 V -->|Malformed / timeout| RT[Retry and repair up to 3 attempts]
 RT --> V
 RT -->|Exhausted| FALL[Offline fallback and error queue]
 FALL --> HUMAN
 V -->|Valid| CRM[(SQLite or PostgreSQL CRM + history)]
 CRM --> SCORE[Deterministic scoring]
 SCORE -->|Low confidence / unreachable| HUMAN
 SCORE -->|Hot| HOT[Booking invitation]
 SCORE -->|Missing fields| ASK[One or two questions]
 SCORE -->|Warm| WARM[Personalized template]
 SCORE -->|Cold| PARK[Park / nurture]
 ASK -->|Reply| CAP
 ASK -->|No reply after 48h| PARK
 HOT -->|Synthetic slot selection| BOOK[Simulated Google Meet preference]
 HOT --> OUT[(Idempotent action outbox)]
 WARM --> OUT
 ASK --> OUT
 BOOK --> OUT
 OUT -->|Cap or opt-out| OPT
 OUT -->|Simulated success| AUDIT[(Masked audit/activity)]
 OUT -->|Delivery failed| ERROR[Durable error queue and retry]
 CRM -->|DB retries exhausted| DEAD[Local dead-letter replay file]
 HUMAN --> AUDIT
 ERROR --> AUDIT
```

The implementation uses a small explicit Python state machine instead of LangGraph: this keeps the demo dependency-light and every transition inspectable. SQLite is accepted by the assignment and avoids hosted credentials. FastAPI serves webhooks, local HTML dashboard and OpenAPI. No external action tools are available to the LLM. The policy and scoring are deterministic.

## 4. API

Example using PowerShell:

```powershell
$body = @{submission_id="sample-001"; name="Synthetic Founder"; email="founder@example.test"; message="I am the founder. We need a CRM. Budget 100000. ASAP."} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/webhooks/website" -ContentType "application/json" -Body $body
```

Instagram: POST `/api/webhooks/instagram` with `{"event_id":"ig-001","username":"synthetic_ig","text":"Need a website. Flexible budget. Next quarter.","email":"synthetic@example.test"}`.
Both accept optional phone/email. Explicitly labelled contact in message is also supported. Sample payloads are in `samples/demo.json`.

| Endpoint | Purpose |
|---|---|
| POST /api/webhooks/website | Normalize website payload |
| POST /api/webhooks/instagram | Normalize Instagram payload |
| GET /api/leads | Masked CRM records |
| GET /api/leads/{id}/activity | Masked activity history |
| GET /api/outbox | Simulated messages and delivery status |
| GET /api/appointments | Simulated Google Meet preferences |
| GET /api/errors | LLM and delivery error queue |
| POST /api/outbox/{id}/retry | Retry failed action with same idempotency key |
| POST /api/expire-waiting?hours=48 | Park unanswered clarifications |
| POST /api/leads/{id}/feedback | Record human outcome |

`APP_TOKEN` optionally protects /api endpoints with X-App-Token; use the dashboard's token input or header. This is a localhost demo, not production auth. Do not expose it publicly or accept real PII.

## 5. Assumptions and tradeoffs

- A tech-services lead is Hot only with concrete need, confirmed budget and urgent timeline (within approximately 30 days), 75+ points; 40–74 points is Warm, otherwise Cold. If Hot gates fail, scores above 75 become Warm. Disqualifying need and safety override to Cold. Missing-info confidence is heuristic, not calibrated probability. See scoring rubric.
- A booking-ready contact must be reachable; Instagram handle counts for simulated DM. Match exact normalized email, phone or handle; India assumed for 10-digit phones. No fuzzy name merge. Conflicting identity matches escalate before merging. Without shared contact across channels, identity cannot reliably be resolved.
- One clarifying message with at most two questions, then conservative score on reply or park after 48h without reply. Run `python -m app.cli expire` periodically (or dashboard API); no background scheduler.
- Max three automated actions per lead lifetime (including reserved failed actions), no outbound to opted out contacts. Same source/event ID + same payload replays original response; changed content with same ID returns 409. Replayed responses are historical snapshots; use CRM for latest status.
- Booking uses explicitly simulated next-day IST slots and records the selected slot and Google Meet platform in a local table; no actual calendar event/Meet URL exists. Optional CONSULTATION_URL can be an approved real scheduler link, but sending remains simulated and confirmed external appointments need a callback. No vendor price, guarantee or availability invented.
- LLM malformed output/timeouts: bounded exponential retry and JSON repair, then rule fallback + human handover/error queue. SQLite errors trigger up to three attempts, then a disk dead letter. PostgreSQL failures return HTTP 503 after retries and require the sender to retry the same event ID. For local SQLite, `python -m app.cli replay` retries original IDs. Delivery retries use stable action ID, persist failures and cancel on opt-out. No live outbound provider. A production outbox needs separate workers, provider idempotency keys and dead-letter monitoring.
- Audit logs mask common emails, phones and structured names; best-effort regex cannot anonymize arbitrary free text. Use **only synthetic data**. SQLite stores normalized contact fields locally; restrict filesystem access, configure auth, encryption, retention and deletion before real data. LLM request masks common PII, not guaranteed full redaction.
- SQLite and PostgreSQL serialize writes including model calls for this small demo. PostgreSQL uses a transaction advisory lock. Concurrency and longer LLM runs can cause busy failures. Move model calls to a worker queue before scaling. No external service claim is made.
- Human outcome feedback is recorded for future rubric analysis, not used to automatically train or change weights.

## 6. Evaluation and tests

```powershell
python -m unittest discover -s tests -v
python -m evaluation.run
python -m evaluation.run --dataset evaluation/challenge.json --variants v2 --output evaluation/results/challenge
```

Measured offline results on 50 synthetic development events:

| Variant | Accuracy | Hot recall | Fields | Routing | Duplicate correctness |
|---|---:|---:|---:|---:|---:|
| v1 deterministic baseline | 90% | 81.25% | 90.5% | 86% | 100% |
| v2 deterministic improved | 100% | 100% | 100% | 100% | 100% |

On a separate 12-event synthetic challenge set (written after v2 was frozen), v2 achieved **75% grade accuracy, 60% Hot recall, 91.7% categorical extraction, 75% routing**. Misses involved semantic phrasing, ERP and invoicing, demonstrating why the development score does not generalize. No API spends occurred in offline runs. See actual confusion matrices, latency, per-class metrics, failure cases and per-event JSON in `evaluation/results/`. Actual live LLM results not present until you run that comparison. The 32 automated tests verify HTTP validation, grounding, status transitions, replay, dedup, booking, consent, cap, provider and CRM faults, delivery retry, and dataset regression. Provider failure tests use mocked HTTP responses, not a live API.

## 7. Deliverables and submission

| Deliverable | Location |
|---|---|
| Runnable application | app/ |
| Workflow diagram | README and docs/workflow.mmd |
| Prompt pack with schema | prompts/ |
| One-page scoring rubric | docs/scoring_rubric.md |
| Main evaluation | evaluation/results/offline/report.md + results.json |
| Challenge evaluation | evaluation/results/challenge/report.md + results.json |
| Labelled dataset + runner | evaluation/ |
| Mini PRD | docs/mini_prd.md |
| Reflection / disclosure | docs/reflection.md |
| Test suite | tests/ |
| Demo script | docs/demo_walkthrough.md |
| Submission and interview prep | docs/submission_checklist.md |

Initialize Git and create an empty public repository named `leadpilot-ai` in your GitHub account:
```powershell
git init
git add .
git status
git commit -m "Build lead qualification workflow and CRM"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/leadpilot-ai.git
git push -u origin main
```

Make additional meaningful commits after you configure and measure the live model (never add your .env, local DB or keys). Record the four-case walkthrough, upload video to your chosen shareable location, check accessibility in a signed-out window, and submit real links via the employer's form before its stated deadline. Do not present a demo URL or GitHub URL you have not created.

## 8. AI-assistant disclosure

ChatGPT assisted with architecture, initial code, synthetic data, documentation, and automated testing. The candidate should independently run the live provider, inspect every module, verify results, edit the reflection to reflect personal work, and be prepared to explain decisions. This is a take-home assignment; no claim of unaided authorship is made.
