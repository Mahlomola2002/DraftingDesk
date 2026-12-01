import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { describe, expect, it } from 'vitest';
import App from '../src/App';
import { createApiClient } from '../src/api';
import { server } from './setup';
import type { ProposalSnapshot } from '../src/types';

const apiBase = 'http://test-api';

function snapshot(overrides: Partial<ProposalSnapshot> = {}): ProposalSnapshot {
  return {
    proposal_id: 'test-proposal',
    status: 'awaiting_user',
    proposal: { clientName: 'Test Client', status: 'draft' },
    missing_fields: ['objective.riskProfileCategory', 'objective.investmentHorizon'],
    question: 'Which risk profile and horizon should guide this proposal?',
    issues: [],
    assumptions: [],
    evidence: {},
    pending_change: null,
    ...overrides,
  };
}

function renderWithApi() {
  return render(<App apiClient={createApiClient({ baseUrl: apiBase })} />);
}

function sse(...updates: ProposalSnapshot[]) {
  const body = updates.map((value, index) => `event: ${index === updates.length - 1 ? 'done' : 'progress'}\ndata: ${JSON.stringify({ stage: index === updates.length - 1 ? 'Ready for review' : 'Extracting adviser details', snapshot: value })}\n\n`).join('');
  return new HttpResponse(body, { headers: { 'Content-Type': 'text/event-stream' } });
}

describe('proposal drafting workflow', () => {
  it('supports a clarification round and continues to review', async () => {
    const user = userEvent.setup();
    server.use(
      http.post(`${apiBase}/api/proposals/draft/stream`, () => sse(snapshot())),
      http.post(`${apiBase}/api/proposals/test-proposal/answers`, () => HttpResponse.json(snapshot({
        status: 'ready_for_review',
        missing_fields: [],
        question: null,
        proposal: { clientName: 'Test Client', status: 'draft', objective: { riskProfileCategory: 'Moderate', investmentHorizon: '5 years+' } },
      }))),
    );

    renderWithApi();
    await user.type(screen.getByLabelText('Adviser notes'), 'Client wants a long-term investment plan.');
    await user.click(screen.getByRole('button', { name: /draft proposal/i }));
    expect(await screen.findByText('We need your input.')).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText('Risk Profile Category'), 'Moderate');
    await user.selectOptions(screen.getByLabelText('Investment Horizon'), '5 years+');
    await user.click(screen.getByRole('button', { name: /^continue$/i }));
    expect(await screen.findByText('Proposal review')).toBeInTheDocument();
  });

  it('shows a pending diff and accepts the change', async () => {
    const user = userEvent.setup();
    const pending = { field: 'introduction', original: 'Old wording', proposed: 'New wording', issues: [] };
    const initial = snapshot({ status: 'ready_for_review', missing_fields: [], question: null, pending_change: pending });
    server.use(
      http.get(`${apiBase}/api/proposals/test-proposal`, () => HttpResponse.json(initial)),
      http.post(`${apiBase}/api/proposals/test-proposal/changes`, async ({ request }) => {
        const body = await request.json() as { accept: boolean };
        expect(body.accept).toBe(true);
        return HttpResponse.json({ ...initial, pending_change: null });
      }),
    );
    window.localStorage.setItem('meridian-proposal-id', 'test-proposal');
    renderWithApi();
    expect(await screen.findByText('Pending change')).toBeInTheDocument();
    expect(screen.getByLabelText('Word-level change diff')).toHaveTextContent('OldNew');
    await user.click(screen.getByRole('button', { name: /^accept$/i }));
    await waitFor(() => expect(screen.queryByText('Pending change')).not.toBeInTheDocument());
  });

  it('explains validation and connection errors with a retry affordance', async () => {
    const user = userEvent.setup();
    server.use(
      http.post(`${apiBase}/api/proposals/draft/stream`, () => HttpResponse.json({ detail: 'Provide notes_text and/or notes_files.' }, { status: 422 })),
    );
    renderWithApi();
    await user.type(screen.getByLabelText('Adviser notes'), 'A note');
    await user.click(screen.getByRole('button', { name: /draft proposal/i }));
    expect(await screen.findByText('Provide notes_text and/or notes_files.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument();
  });

  it('lets the adviser reject a pending change', async () => {
    const pending = { field: 'needs', original: 'Original', proposed: 'Proposed', issues: [] };
    const initial = snapshot({ status: 'ready_for_review', missing_fields: [], question: null, pending_change: pending });
    server.use(
      http.get(`${apiBase}/api/proposals/test-proposal`, () => HttpResponse.json(initial)),
      http.post(`${apiBase}/api/proposals/test-proposal/changes`, () => HttpResponse.json({ ...initial, pending_change: null })),
    );
    window.localStorage.setItem('meridian-proposal-id', 'test-proposal');
    renderWithApi();
    expect(await screen.findByText('Pending change')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /reject/i }));
    await waitFor(() => expect(screen.queryByText('Pending change')).not.toBeInTheDocument());
  });
});
