# Meridian drafting desk

React + TypeScript + Vite + Tailwind frontend for the FastAPI proposal backend.

## Run locally

From this directory:

```bash
npm install
copy .env.example .env
npm run dev
```

Open `http://localhost:3000`. The backend's default CORS setting already allows that origin:

```bash
uvicorn app.main:app --reload --reload-dir app
```

For development without FastAPI or Ollama, set `VITE_MOCK_MODE=true` in `.env`. The mock client includes an awaiting-user clarification, a review snapshot with issues/assumptions/evidence, and a pending-change diff. In mock mode, include `review` or `change` in the notes to reach those canned paths.

The Vite bridge serves the existing `challenge-generator.html` at `/proposal-tool.html` and copies it into the production bundle. This keeps the editor same-origin so `window.loadProposal(proposal)` and the editor's `data-field` paths are available to the review panel.

The initial draft uses `POST /api/proposals/draft/stream` with Server-Sent Events. The UI receives live stage snapshots and heartbeat updates while Ollama is working, then loads the proposal editor only after a final reviewable snapshot arrives. The original `POST /api/proposals/draft` endpoint remains available for non-streaming clients.

## Checks

```bash
npm run typecheck
npm test -- --run
npm run lint
npm run build
```

## Integration notes

The existing editor exposes `window.loadProposal()` and reliable `data-field` markers for prose fields, but it does not expose a public read-current-proposal function or single-field setter. The UI therefore focuses issues and reads text selections from those markers, and warns before any later full proposal reload. A production-safe backend extension would be `PUT /api/proposals/{id}/proposal` (or an equivalent field-level sync endpoint) so adviser edits can be persisted before applying an accepted change.

The frontend does not modify backend code, log client notes, send analytics, or mark proposals complete.
