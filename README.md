# Meridian AI Proposal Assistant

An AI-assisted drafting desk that turns messy adviser notes into a structured investment proposal for human review.

This project was built for the Meridian AI engineering assessment. It keeps the existing proposal editor as the final rendering and review surface, while adding a workflow around it for template management, note extraction, clarification, drafting, validation and controlled rewriting.

All client, adviser and company information used in this project is fictional.

## Contents

- [Problem statement](#problem-statement)
- [Solution summary](#solution-summary)
- [What was built](#what-was-built)
- [End-to-end user journey](#end-to-end-user-journey)
- [How the system works](#how-the-system-works)
- [Architecture](#architecture)
- [Key design decisions](#key-design-decisions)
- [API surface](#api-surface)
- [Running the project](#running-the-project)
- [Demo walkthrough](#demo-walkthrough)
- [Assumptions](#assumptions)
- [Limitations and trade-offs](#limitations-and-trade-offs)
- [What I would build next](#what-i-would-build-next)
- [Suggested changes to the existing proposal tool](#suggested-changes-to-the-existing-proposal-tool)
- [Testing](#testing)

## DEMO VIDEO
https://drive.google.com/file/d/1AMZbPYzKHu9MN9lKtpZ0sI6jK5bV_kuA/view?usp=sharing

## Problem statement

Portfolio Managers already have a proposal tool that works once its fields are complete. The slow and error-prone part happens before that: translating free-text meeting notes into the tool's structured fields and narrative sections.

Real adviser notes are often:

- incomplete or vague;
- written in shorthand;
- mixed with follow-up actions and irrelevant details;
- supplied as a voice-note transcript or uploaded document;
- missing important facts such as the investment amount or time horizon; and
- inconsistent with the information required by the proposal schema.

The risk is not only administrative delay. If an AI fills missing financial facts by guessing, the resulting proposal may be misleading and difficult for an adviser to audit.

The assessment therefore asks for a workflow where a Portfolio Manager can provide free-text notes or a voice-note transcript and receive a draft proposal that is ready for adviser review.

## Solution summary

Meridian AI Proposal Assistant adds a guided workflow around the existing proposal editor:

1. The adviser uploads the firm's fictional templates.
2. The system parses and indexes template sections for style and structure retrieval.
3. The adviser enters notes as text or uploads a supported document.
4. An extraction agent identifies facts and records evidence from the notes.
5. Deterministic application code normalises values and checks required fields.
6. If required information is missing, the workflow pauses and asks a consolidated clarification question.
7. Once the adviser answers, the session resumes without starting over.
8. A drafting agent writes only approved narrative fields and selects a compatible model portfolio.
9. Deterministic validation and a critique agent check the draft before review.
10. The proposal is loaded into the original editor, where the adviser can inspect, rewrite, accept or reject changes.

The core product decision is that the AI assists with preparation; it does not silently make or approve the final investment decision.

## What was built

### Frontend

The React/Vite drafting desk provides:

- a minimal template library;
- template upload and management;
- a focused draft desk for notes, files and adviser instructions;
- live drafting progress through Server-Sent Events;
- a clarification view with structured missing-field inputs;
- a review workspace for the generated proposal;
- evidence, assumptions and issue visibility;
- highlight-to-rewrite for individual prose sections;
- accept/reject controls for proposed changes; and
- a same-origin bridge to the existing `challenge-generator.html` editor.

### Backend

The FastAPI backend provides:

- template ingestion for `.txt`, `.md`, `.pdf` and `.docx` files;
- section-aware template chunking and sanitisation;
- Chroma-backed template storage;
- keyword and hybrid retrieval utilities;
- Google ADK agent orchestration;
- local Ollama model integration through LiteLLM;
- structured extraction and critique agents;
- deterministic field normalisation and proposal validation;
- clarification pauses and resumable sessions;
- SSE progress updates for long-running drafts;
- highlight-to-rewrite and typed-instruction flows; and
- a proposal snapshot contract that is compatible with `window.loadProposal()`.

## End-to-end user journey

### 1. Upload company templates

The adviser first uploads fictional company templates. The ingestion pipeline:

1. reads the document;
2. splits it into recognised sections such as `introduction`, `needs`, `process`, `rationale` and `risk_profile`;
3. masks obvious emails, phone numbers, currency amounts and optionally known client names;
4. stores the sanitised chunks and metadata; and
5. creates embeddings for the persistent template collection.

Templates are treated as style references. Their client names, amounts and personal details are not allowed to become facts in a new proposal.

### 2. Add adviser notes

The adviser can paste notes into the Draft Desk or upload supported documents. The backend accepts plain text, Markdown, PDF and DOCX content. Audio transcription is not included yet, so a voice note must currently be transcribed before submission.

### 3. See live progress

The streaming draft endpoint immediately creates a proposal session and emits progress snapshots. The frontend can show stages such as:

- extracting adviser details;
- preparing the proposal;
- checking the draft;
- reviewing the draft;
- clarification needed; and
- ready for review.

This avoids the poor user experience of a blank page while a local model is running.

### 4. Clarify missing information

The system never treats an absent required fact as permission to invent it. Required fields currently include:

- client name;
- total investment;
- currency;
- risk profile category; and
- investment horizon.

If one or more are missing, the workflow stores the extracted fields, emits one consolidated question and sets the proposal to `awaiting_user`.

### 5. Generate and review the draft

After clarification, the workflow resumes from the same proposal session. The drafting agent uses the confirmed fields, adviser notes, answers and a small template-style context to produce the narrative. The result is validated before it is passed to the existing proposal editor.

### 6. Make a controlled change

The adviser can select a prose section and request a rewrite. The system returns a proposed change rather than applying it automatically. The adviser can accept or reject the change after reviewing the diff.

## How the system works

The main workflow is:

```text
Template upload
      |
      v
Parse -> chunk -> sanitise -> index

Adviser notes / files
      |
      v
Create proposal session
      |
      v
Extract structured facts + evidence
      |
      v
Normalise values and check required fields
      |
      +--> missing fields --> ask adviser --> resume same session
      |
      v
Retrieve small template style context
      |
      v
Draft whitelisted prose + choose model
      |
      v
Validate proposal -> critique -> retry if needed
      |
      v
Load proposal into existing editor
      |
      v
Adviser reviews, rewrites, accepts or rejects
```

### Extraction

The extraction agent receives the notes, optional adviser query and any follow-up answers. It returns fields with short evidence quotes. The application then filters the response against the allowed schema and normalises values in code.

For example, values such as `R8.5m` are converted to the plain digit string expected by the proposal data contract. This keeps formatting and validation outside the model wherever possible.

### Completeness and validation

The application owns the required-field rules, enum values, model currencies, number formats, defaults and allocation checks. These rules are implemented in `app/domain/` rather than delegated to a language model.

This means a model cannot complete a proposal by inventing a missing investment amount or silently changing a controlled enum.

### Template retrieval

The template store keeps section-level chunks with metadata such as filename, client type, mandate type and currency.

The retrieval layer supports:

- BM25 keyword ranking;
- dense retrieval through the configured Ollama embedding model;
- reciprocal-rank fusion;
- metadata boosts; and
- optional listwise LLM reranking.

Draft preparation uses a fast keyword-oriented path and passes only a small style context to the drafting model. This reduces latency and avoids turning one draft into a chain of unnecessary model calls.

### Drafting

The drafting agent is restricted to:

- selecting `balanced`, `global-growth`, `income` or no model;
- writing approved prose fields; and
- following confirmed facts and adviser instructions.

The model does not write allocations, fees, investment amounts or other controlled numeric fields. Those come from the application's schema, normalisation and model-portfolio logic.

The drafter returns plain JSON text and the workflow parses it with `DraftOutput`. This is deliberate: during testing, the local Qwen model could stop early when ADK enforced an open-ended dictionary response schema. Plain JSON plus application-side validation was more reliable for this local model.

### Critique loop

After deterministic validation, a critique agent checks:

- traceability of figures and factual claims;
- risk, horizon and model consistency;
- audience and greeting;
- template leakage;
- completeness and filler; and
- unsupported guarantees or compliance-sensitive language.

The workflow can send critique feedback back to the drafter up to `MAX_CRITIQUE_ITERATIONS`. Unresolved issues are returned to the adviser instead of being hidden.

### Streaming

The endpoint `POST /api/proposals/draft/stream` returns `text/event-stream` progress events. It sends snapshots while the extraction, retrieval, drafting and critique work is running. The existing non-streaming endpoint remains available for clients that prefer a single response.

## Architecture

```text
React + Vite frontend
  - Draft Desk
  - Template Library
  - Clarification UI
  - Review workspace
  - SSE client
          |
          | HTTP / SSE
          v
FastAPI application
  - proposal routes
  - template routes
  - service layer
  - session/runtime wrapper
          |
          v
Google ADK agent graph
  Orchestrator
    |- Drafting workflow
    |    |- Extractor
    |    |- Drafter
    |    |- Critic
    |    |- deterministic validator
    |    '- clarification pause
    |- Decider
    '- Rewriter
          |
          +--> LiteLLM -> Ollama chat model
          +--> Chroma template store
          '- SQLite or in-memory ADK sessions
```

### Main components

| Component | Responsibility |
|---|---|
| `frontend/src/App.tsx` | Draft Desk, template library, clarification and review flows |
| `frontend/src/api.ts` | HTTP and SSE client, including mock mode |
| `app/main.py` | FastAPI application, lifespan and exception handling |
| `app/api/routes_proposals.py` | Draft, stream, answer, rewrite and change endpoints |
| `app/api/routes_templates.py` | Template upload, listing and deletion |
| `app/services/proposal_service.py` | Proposal sessions, snapshots and workflow actions |
| `app/core/runtime.py` | ADK Runner and session-service wrapper |
| `app/agents/workflow.py` | Extraction, completeness, draft, validation and critique loop |
| `app/agents/orchestrator.py` | Routes draft, rewrite, field edit and instruction modes |
| `app/domain/` | Schema, normalisation, validation, assembly and JSON handling |
| `app/templates_store/` | Parsing, section chunking, sanitisation and Chroma storage |
| `app/retrieval/` | BM25, dense retrieval, fusion and optional reranking |
| `challenge-generator.html` | Existing proposal editor loaded through the review bridge |

## Key design decisions

### Human-in-the-loop by default

The adviser remains responsible for missing facts, proposal approval and accepted rewrites. The system pauses for required information and presents changes as reviewable diffs.

### Deterministic code around probabilistic models

Language models are useful for extraction, prose and critique. They are not the right place to enforce required fields, number formats, model currencies or allocation integrity. Those rules live in application code.

### Separate facts from writing style

Adviser notes and confirmed answers are the source of truth for client facts. Templates influence wording and structure only. This separation limits cross-client leakage.

### Keep the existing editor

The original editor already understands the proposal schema and has reliable field markers. Building the workflow alongside it reduced risk and preserved the user's existing review surface.

### Stream progress before optimising infrastructure

The first user-experience problem was the blank wait. SSE progress makes the workflow understandable while the local model runs. A production queue could later move the work to background jobs without changing the frontend contract.

### Local models for the assessment

Ollama keeps the prototype self-contained and avoids sending fictional assessment data to an external provider. The trade-off is slower inference and more variable structured-output behaviour than a hosted production model.

### Fail visibly

Agent output is cleared before retries so stale results are not reused. Invalid model output is retried and surfaced as an actionable issue if it cannot be repaired. A failed stream is marked `needs_attention` rather than appearing to be permanently active.

## API surface

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/templates` | Upload and index template files |
| `GET` | `/api/templates` | List indexed templates |
| `DELETE` | `/api/templates/{id}` | Remove an indexed template |
| `POST` | `/api/proposals/draft` | Create a draft and wait for one response |
| `POST` | `/api/proposals/draft/stream` | Create a draft and stream progress snapshots |
| `GET` | `/api/proposals/{id}` | Read the current proposal snapshot |
| `POST` | `/api/proposals/{id}/answers` | Submit clarification answers and resume |
| `POST` | `/api/proposals/{id}/rewrite` | Rewrite one selected prose field |
| `POST` | `/api/proposals/{id}/instruction` | Route a typed instruction through the decider |
| `POST` | `/api/proposals/{id}/changes` | Accept or reject a pending change |
| `GET` | `/health` | Liveness check |

Proposal snapshots contain:

- `status`;
- `proposal`;
- `missing_fields`;
- `question`;
- `issues`;
- `assumptions`;
- `evidence`; and
- `pending_change`.

## Running the project

### Prerequisites

- Python 3.12;
- Node.js and npm;
- Ollama; and
- the fictional project files in this repository.

### Start Ollama models

```powershell
ollama pull qwen3.5:4b
ollama pull qwen3-embedding:0.6b
```

The default configuration disables Qwen thinking because thinking-only responses can leave structured output empty. The relevant setting is:

```text
LLM_THINK=false
```

### Start the backend on Windows

From `proposal-backend`:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
python -m uvicorn app.main:app --reload --reload-dir app
```

The backend is available at `http://localhost:8000` and the API documentation at `http://localhost:8000/docs`.

### Start the backend on macOS or Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload --reload-dir app
```

### Start the frontend

In a second terminal:

```powershell
cd frontend
npm install
Copy-Item .env.example .env
npm run dev
```

Open `http://localhost:3000`.

For a frontend-only demonstration without FastAPI or Ollama, set:

```text
VITE_MOCK_MODE=true
```

Mock mode includes a clarification path, review snapshot, evidence and a pending-change diff.

### Persistence

The example configuration uses:

```text
SESSION_DB_URL=sqlite+aiosqlite:///./data/sessions.db
```

This allows paused proposal sessions to survive a backend restart. Without a session database, sessions are held in memory and old proposal IDs will return `404` after a restart.

## Demo walkthrough

1. Open the Template Library.
2. Upload the fictional templates from `sample-notes/templates`.
3. Open the Draft Desk.
4. Paste a realistic or deliberately incomplete adviser note.
5. Start the streamed draft and point out the progress stages.
6. If clarification appears, explain that the system is refusing to guess.
7. Submit the missing amount, currency, risk category or horizon.
8. Show the generated proposal in the existing editor.
9. Open evidence, assumptions and issues.
10. Highlight one paragraph and request a concise rewrite.
11. Accept or reject the proposed change.

A good demo uses one complete scenario and one deliberately vague scenario. The complete scenario proves the end-to-end path; the vague scenario demonstrates the safety boundary.

## Assumptions

The following decisions were made where the assessment did not define a complete business rule:

1. The required minimum information is client name, total investment, currency, risk profile and investment horizon.
2. `Discretionary` is the default mandate when the notes do not specify a mandate. This should be confirmed with the business before production use.
3. `client` is the default greeting target unless the adviser explicitly asks for an adviser-facing letter.
4. The model-risk compatibility mapping in `app/domain/schema.py` is an implementation assumption, not regulated advice.
5. Template content is treated as style guidance and is sanitised before indexing.
6. The proposal remains a draft until the adviser reviews it.
7. All assessment data is fictional and must remain fictional during testing.
8. The current user identity is supplied through the `X-User-Id` header. This is a development placeholder, not authentication.
9. The existing editor remains the system of record for the final visual proposal during this prototype.

## Limitations and trade-offs

### Local model latency

Ollama is useful for a self-contained assessment demo, but local inference can take a noticeable amount of time. SSE progress improves the experience, but it does not make inference itself faster.

### No audio transcription yet

The backend accepts text, Markdown, PDF and DOCX. A recorded voice note must be transcribed before it enters the workflow. Audio transcription is a planned extension.

### Development authentication only

The `X-User-Id` header separates sessions during development, but there is no login, permissions model or adviser identity verification.

### Single-process coordination

The current runtime does not provide a distributed job queue or a per-proposal lock. Production deployment would need concurrency controls so two actions cannot update the same proposal at the same time.

### Editor synchronisation

The existing editor exposes `window.loadProposal()` and field markers, but it does not expose a public read-current-proposal function or field-level setter. The review workspace therefore focuses fields and relies on the backend proposal state for accepted changes.

### Model output variability

Small local models can return malformed or incomplete JSON. The system uses retries, concise prompts, tolerant JSON parsing and application-side validation, but a stronger model or constrained generation service would be preferable for production.

## What I would build next

### 1. Voice-note ingestion

Add an audio upload path using speech-to-text, then show the transcript to the adviser for confirmation before extraction.

### 2. Background jobs and cancellation

Move long-running drafting work to a job queue with cancellation, retry policy, timeouts and resumable job status. Keep the same SSE or WebSocket progress contract for the frontend.

### 3. Production identity and auditability

Replace `X-User-Id` with real authentication, role-based access and an audit trail showing who uploaded templates, answered questions, accepted changes or approved a proposal.

### 4. Evaluation and observability

Create a labelled evaluation set covering complete notes, vague notes, contradictions, financial figures, replacement business and different currencies. Measure:

- extraction precision and recall;
- clarification accuracy;
- unsupported-figure rate;
- template leakage rate;
- JSON completion rate;
- end-to-end latency; and
- adviser acceptance of generated wording.

### 5. Stronger structured generation

Use a model or provider with reliable JSON-schema support, or split the drafting output into smaller field-level calls. This would reduce the risk of one long response being truncated.

### 6. Field-level editor synchronisation

Add backend and editor APIs for reading current values and updating one field. This would allow adviser edits made directly in the existing editor to be persisted and reconciled with accepted AI changes.

### 7. Better business-rule governance

Move model compatibility, defaults and required fields into versioned configuration owned by the business or compliance team rather than keeping them only in code.

## Suggested changes to the existing proposal tool

I would keep the existing editor rather than replace it for this stage. It already provides the proposal schema and a familiar final review surface. Replacing it would add unnecessary product risk before the drafting workflow is proven.

I would suggest these targeted changes:

1. **Expose a documented proposal state API.** Add a public method to read the current proposal and update one field at a time.
2. **Expose structured validation errors.** Return field paths, severity and user-readable fixes instead of only rendering errors visually.
3. **Add an explicit draft status.** Distinguish `draft`, `needs_attention`, `ready_for_review` and `approved` in the tool itself.
4. **Support evidence metadata.** Allow a field to carry its source note or adviser confirmation so the reviewer can inspect provenance.
5. **Add an approval event.** Record who approved the final proposal and when.
6. **Separate client facts from prose.** Keep numerical and regulated fields in a controlled data model rather than allowing free-form editor text to override them.
7. **Improve accessibility and responsive behaviour.** Ensure the editor works well on smaller screens for advisers working away from their desk.

## Project layout

```text
proposal-backend/
  app/
    agents/
      orchestrator.py       Routes proposal actions
      workflow.py           Extraction, clarification, draft and critique loop
      extractor.py          Structured fact extraction
      drafter.py            Proposal prose and model selection
      critic.py             Draft review
      rewriter.py           Single-section rewrite
    api/
      routes_proposals.py   Draft, stream, answer and rewrite endpoints
      routes_templates.py   Template endpoints
    core/
      llm.py                Ollama/LiteLLM model factory
      runtime.py            ADK Runner and session services
    domain/
      schema.py             Proposal contract and business assumptions
      normalizers.py        Value normalisation
      validator.py          Deterministic validation
      assembly.py           Build proposal JSON
    retrieval/              BM25, dense retrieval, fusion and reranking
    templates_store/        Parse, sanitise, embed and store templates
    services/               Proposal and document services
  frontend/
    src/
      App.tsx               Main drafting desk and review flow
      api.ts                HTTP/SSE client
      styles.css            UI styling
    tests/                  Frontend tests
  tests/                    Backend tests and workflow fakes
  scripts/
    check_ollama.py         Local model diagnostic
  .env.example              Configuration template
  requirements.txt          Python dependencies
```

## Testing

Backend tests use fake LLMs where possible, so the deterministic domain and workflow tests do not need Ollama:

```bash
pytest
```

The frontend checks are:

```bash
cd frontend
npm run typecheck
npm test -- --run
npm run lint
npm run build
```

For local model diagnostics:

```bash
python scripts/check_ollama.py
```

## Final summary

This project treats proposal drafting as a controlled workflow rather than a single prompt. It combines language-model flexibility for messy notes and professional prose with deterministic code for schema rules, missing information, validation and review state.

The result is a practical assistant for the Portfolio Manager: less manual transcription, clearer handling of uncertainty, visible progress, template consistency and a final proposal that still requires human review before it is used.
