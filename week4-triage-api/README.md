# Week 4: Support Triage API

A FastAPI service that turns support tickets into grounded support triage responses using tool calling, policy-document retrieval, guardrails, and evaluation checks.

The API uses the Groq-hosted `openai/gpt-oss-120b` model for the agent and Gemini embeddings for policy search.

## Features

- Classifies tickets as `billing`, `shipping`, `bug`, or `other`
- Looks up order status and refund eligibility from fake order data
- Searches local support policies using retrieval-augmented generation
- Escalates uncertain or unsafe responses for human review
- Prevents unsupported policy citations and invented service claims
- Applies a per-IP in-memory rate limit
- Logs request metadata without storing ticket bodies or customer emails
- Reuses the same triage function in the API and evaluation script

## Project Files

| File | Purpose |
|---|---|
| `main.py` | FastAPI application, request/response models, health endpoint, and rate limiting |
| `service.py` | Shared triage entry point, guardrails, escalation, and request logging |
| `agent.py` | Groq tool-calling loop, final-answer parsing, and recovery from tool-call formatting errors |
| `tools.py` | Agent tools and fake order/refund data |
| `rag.py` | Policy chunking, embeddings, cache, and similarity search |
| `prompts.py` | System instructions for classification and grounded replies |
| `evaluate.py` | Evaluation runner and stricter transcript checks |
| `eval_tickets.json` | 14 evaluation tickets |
| `policies/` | Account, billing, cancellation, escalation, refund, and shipping policies |
| `triage_log.jsonl` | Append-only metadata log; created when requests run |

## Prerequisites

- Python 3.10 or newer
- A Groq API key
- A Google Gemini API key

The dependencies for this folder are listed in the repository-root `requirements.txt`.

## Setup

From the repository root:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Create or update the repository-root `.env` file:

```env
GROQ_API_KEY=your_groq_api_key
GEMINI_API_KEY=your_gemini_api_key
```

## Run the API

Start the server from this folder:

```powershell
cd week4-triage-api
uvicorn main:app --reload
```

- API: `http://127.0.0.1:8000`
- Swagger UI: `http://127.0.0.1:8000/docs`
- ReDoc: `http://127.0.0.1:8000/redoc`

## API Endpoints

### `GET /health`

Returns the service status.

```json
{"status": "ok"}
```

### `POST /triage`

Triage a single support ticket.

```json
{
  "id": "TICKET-001",
  "subject": "Refund request",
  "body": "Order A125 wasn't what I expected. I would like a refund.",
  "customer_email": "customer@example.com",
  "order_id": "A125"
}
```

The request fields have the following limits:

| Field | Required | Limit |
|---|---:|---:|
| `subject` | Yes | 200 characters; cannot be blank |
| `body` | Yes | 4000 characters; cannot be blank |
| `id` | No | 50 characters |
| `customer_email` | No | 200 characters |
| `order_id` | No | 50 characters |

Example with PowerShell:

```powershell
$body = @{
  id = "TICKET-001"
  subject = "Where is my order?"
  body = "Can you tell me where order A123 is?"
  customer_email = "customer@example.com"
  order_id = "A123"
} | ConvertTo-Json

Invoke-RestMethod -Uri "http://127.0.0.1:8000/triage" `
  -Method Post -ContentType "application/json" -Body $body
```

The response includes the selected category, customer reply, policy citations, tool trace, escalation state, guardrail results, and latency.

## Guardrails

Before sending an answer, `service.py` checks for:

- An unfinished agent result, missing category, or parsing failure
- Policy citations to chunks that were never retrieved
- Policy-related tickets in which policy search was skipped
- Timeframes in replies that are not supported by a retrieved policy
- Policy or service denials that are not supported by policy citations
- Explicit uncertainty from the policy retrieval path

Unsafe replies are replaced with a neutral escalation message. The original reply is retained internally as `original_reply`, and the escalation is added to the tool trace.

## Request Logging

Each request appends one JSON object to `triage_log.jsonl`. The log includes the ticket ID, category, tools used, policy sources, escalation state, guardrail reasons, latency, and errors. Ticket bodies and customer emails are intentionally omitted.

## Evaluation

Run the 14-ticket evaluation from this folder:

```powershell
python evaluate.py final
```

The runner saves results to `eval_results_final.json`.

Other useful commands:

```powershell
python evaluate.py after
python evaluate.py after E12 E14
python evaluate.py --rescore after
```

The final argument is a run label. Optional ticket IDs limit the run to selected cases.

`--rescore` re-applies the current checks to an existing `eval_results_<label>.json` file without calling the API or models again.

Each evaluation case is checked for applicable requirements:

- Expected category
- Required policy retrieval and citation
- Required and forbidden tools
- Citation grounding
- Invented or unsupported claims
- `policy_confirmed = false` for uncovered topics
- Human escalation for uncovered topics

A ticket passes only when every applicable check passes.

## Evaluation Results

| Saved run | Passed | Accuracy | Notes |
|---|---:|---:|---|
| Baseline | 8/14 | 57% | Original behavior before the fixes |
| After fixes | 12/14 | 86% | Remaining failures were E12 and E14 |
| Final run | 2/14 | 14% | The saved run was hit by Groq free-tier RPD 429 errors after the first tests |

The final run count is not a reliable measure of agent quality: 11 of 14 tickets in `eval_results_final.json` contain model rate-limit errors rather than completed agent results. Re-run the evaluation after restoring model quota.

### Observed improvements

- Added an explicit policy-search rule for bug and account tickets
- Added structural checks for unsupported citations and uncovered topics
- Added an escalation guardrail for policy uncertainty
- Improved failed-generation recovery when Groq formats a final JSON answer as a tool call
- Normalized quotation marks and other characters in evaluation matching

### Evaluation lessons

- Curly apostrophes defeated simple phrase checks
- A forbidden phrase could also appear in an honest or unsupported response
- Structural checks such as `policy_confirmed` and `escalated` are more reliable than phrase matching alone
- A passing transcript should be read as well as counted; a checklist is not a complete claim-grounding check

## Known Limitations

- Policy citations prove that a chunk was retrieved, not that every claim in the reply is supported by that chunk
- In-memory rate limiting resets on restart and is not suitable for multiple API processes
- The reference date and order data in `tools.py` are fictional and fixed
- Embedding vectors are cached locally, but cache entries and policy chunk definitions must remain aligned
- Agent output and live model availability can vary between runs
- The API is unauthenticated and the stored data is fake
- The evaluation has only 14 tickets, so its accuracy is a directional indicator rather than a production benchmark
- A more robust future check would use a separate model or deterministic validator to compare each claim with its cited excerpt
