import type { ProposalSnapshot, TemplateInfo } from './types';
import { makeDemoProposal } from './types';

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
    public readonly detail?: string,
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

export interface ProposalStreamUpdate {
  stage: string;
  snapshot: ProposalSnapshot;
}

export interface ApiClient {
  listTemplates(signal?: AbortSignal): Promise<TemplateInfo[]>;
  uploadTemplates(input: {
    files: File[];
    clientType?: string;
    mandateType?: string;
    currency?: string;
    clientNames?: string;
  }, signal?: AbortSignal): Promise<TemplateInfo[]>;
  deleteTemplate(docId: string, signal?: AbortSignal): Promise<void>;
  draft(input: { notesText: string; notesFiles: File[]; query?: string }, signal?: AbortSignal): Promise<ProposalSnapshot>;
  draftStream(input: { notesText: string; notesFiles: File[]; query?: string }, onUpdate: (update: ProposalStreamUpdate) => void, signal?: AbortSignal): Promise<ProposalSnapshot>;
  getProposal(id: string, signal?: AbortSignal): Promise<ProposalSnapshot>;
  answer(id: string, input: { reply?: string; answers?: Record<string, string> }, signal?: AbortSignal): Promise<ProposalSnapshot>;
  rewrite(id: string, input: { field_path: string; selected_text: string; instruction?: string }, signal?: AbortSignal): Promise<ProposalSnapshot>;
  instruction(id: string, instruction: string, signal?: AbortSignal): Promise<ProposalSnapshot>;
  resolveChange(id: string, accept: boolean, signal?: AbortSignal): Promise<ProposalSnapshot>;
}

type FetchLike = (input: RequestInfo | URL, init?: RequestInit) => Promise<Response>;

function friendlyMessage(status: number, detail: string): string {
  if (status === 404) return 'That proposal could not be found. It may have expired or been removed.';
  if (status === 409) return detail || 'This proposal is not ready for that action yet.';
  if (status === 422) return detail || 'Please check the information provided and try again.';
  if (status === 502) return detail || 'The AI model returned no usable output. Check Ollama and retry.';
  if (status === 503) return detail || 'The drafting service cannot reach Ollama. Check that Ollama is running and retry.';
  if (status >= 500) return 'The drafting service is unavailable. Check that the backend and Ollama are reachable.';
  return detail || 'Something went wrong while contacting the drafting service.';
}

async function readDetail(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: string };
    return body.detail ?? '';
  } catch {
    return '';
  }
}

export function createApiClient(options: {
  baseUrl?: string;
  userId?: string;
  fetcher?: FetchLike;
} = {}): ApiClient {
  const baseUrl = (options.baseUrl ?? import.meta.env.VITE_API_BASE ?? 'http://localhost:8000').replace(/\/$/, '');
  const userId = options.userId ?? import.meta.env.VITE_USER_ID ?? 'default';
  const fetcher = options.fetcher ?? fetch;

  async function request<T>(path: string, init: RequestInit = {}, signal?: AbortSignal): Promise<T> {
    const headers = new Headers(init.headers);
    headers.set('X-User-Id', userId);
    if (!(init.body instanceof FormData)) headers.set('Content-Type', 'application/json');
    let response: Response;
    try {
      response = await fetcher(`${baseUrl}${path}`, { ...init, headers, signal });
    } catch (error) {
      if (error instanceof DOMException && error.name === 'AbortError') throw error;
      throw new ApiError(0, 'The backend is not reachable. Check the API URL and that FastAPI is running.');
    }
    if (!response.ok) {
      const detail = await readDetail(response);
      throw new ApiError(response.status, friendlyMessage(response.status, detail), detail);
    }
    if (response.status === 204) return undefined as T;
    return (await response.json()) as T;
  }

  async function streamRequest(
    path: string,
    body: FormData,
    onUpdate: (update: ProposalStreamUpdate) => void,
    signal?: AbortSignal,
  ): Promise<ProposalSnapshot> {
    const headers = new Headers({ 'X-User-Id': userId });
    let response: Response;
    try {
      response = await fetcher(`${baseUrl}${path}`, { method: 'POST', headers, body, signal });
    } catch (error) {
      if (error instanceof DOMException && error.name === 'AbortError') throw error;
      throw new ApiError(0, 'The backend is not reachable. Check the API URL and that FastAPI is running.');
    }
    if (!response.ok) {
      const detail = await readDetail(response);
      throw new ApiError(response.status, friendlyMessage(response.status, detail), detail);
    }
    if (!response.body) throw new ApiError(0, 'The backend did not provide a streaming response.');

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    let lastSnapshot: ProposalSnapshot | null = null;
    let streamError: ApiError | null = null;

    const consumeBlock = (block: string) => {
      let event = 'message';
      const dataLines: string[] = [];
      block.split(/\r?\n/).forEach((line) => {
        if (line.startsWith('event:')) event = line.slice(6).trim();
        if (line.startsWith('data:')) dataLines.push(line.slice(5).trim());
      });
      if (!dataLines.length) return;
      const payload = JSON.parse(dataLines.join('\n')) as ProposalStreamUpdate & { detail?: string; status?: number };
      if (event === 'error') {
        streamError = new ApiError(payload.status ?? 502, payload.detail ?? 'The streamed drafting request failed.');
        return;
      }
      if (payload.snapshot) {
        lastSnapshot = payload.snapshot;
        onUpdate({ stage: payload.stage || 'Working', snapshot: payload.snapshot });
      }
    };

    while (true) {
      const { done, value } = await reader.read();
      buffer += decoder.decode(value ?? new Uint8Array(), { stream: !done });
      let boundary = buffer.indexOf('\n\n');
      while (boundary >= 0) {
        consumeBlock(buffer.slice(0, boundary));
        buffer = buffer.slice(boundary + 2);
        boundary = buffer.indexOf('\n\n');
      }
      if (done) break;
    }
    if (buffer.trim()) consumeBlock(buffer);
    if (streamError) throw streamError;
    if (!lastSnapshot) throw new ApiError(0, 'The drafting stream ended before a proposal snapshot was received.');
    return lastSnapshot;
  }

  return {
    listTemplates: (signal) => request<TemplateInfo[]>('/api/templates', {}, signal),
    uploadTemplates: ({ files, clientType, mandateType, currency, clientNames }, signal) => {
      const body = new FormData();
      files.forEach((file) => body.append('files', file));
      if (clientType) body.append('client_type', clientType);
      if (mandateType) body.append('mandate_type', mandateType);
      if (currency) body.append('currency', currency);
      if (clientNames) body.append('client_names', clientNames);
      return request<TemplateInfo[]>('/api/templates', { method: 'POST', body }, signal);
    },
    deleteTemplate: (docId, signal) => request<void>(`/api/templates/${encodeURIComponent(docId)}`, { method: 'DELETE' }, signal),
    draft: ({ notesText, notesFiles, query }, signal) => {
      const body = new FormData();
      if (notesText) body.append('notes_text', notesText);
      notesFiles.forEach((file) => body.append('notes_files', file));
      if (query) body.append('query', query);
      return request<ProposalSnapshot>('/api/proposals/draft', { method: 'POST', body }, signal);
    },
    draftStream: ({ notesText, notesFiles, query }, onUpdate, signal) => {
      const body = new FormData();
      if (notesText) body.append('notes_text', notesText);
      notesFiles.forEach((file) => body.append('notes_files', file));
      if (query) body.append('query', query);
      return streamRequest('/api/proposals/draft/stream', body, onUpdate, signal);
    },
    getProposal: (id, signal) => request<ProposalSnapshot>(`/api/proposals/${encodeURIComponent(id)}`, {}, signal),
    answer: (id, input, signal) => request<ProposalSnapshot>(`/api/proposals/${encodeURIComponent(id)}/answers`, { method: 'POST', body: JSON.stringify(input) }, signal),
    rewrite: (id, input, signal) => request<ProposalSnapshot>(`/api/proposals/${encodeURIComponent(id)}/rewrite`, { method: 'POST', body: JSON.stringify(input) }, signal),
    instruction: (id, instruction, signal) => request<ProposalSnapshot>(`/api/proposals/${encodeURIComponent(id)}/instruction`, { method: 'POST', body: JSON.stringify({ instruction }) }, signal),
    resolveChange: (id, accept, signal) => request<ProposalSnapshot>(`/api/proposals/${encodeURIComponent(id)}/changes`, { method: 'POST', body: JSON.stringify({ accept }) }, signal),
  };
}

function mockSnapshot(status: ProposalSnapshot['status'], overrides: Partial<ProposalSnapshot> = {}): ProposalSnapshot {
  return {
    proposal_id: 'mock-proposal-001',
    status,
    proposal: makeDemoProposal(),
    missing_fields: [],
    question: null,
    issues: [],
    assumptions: [],
    evidence: {},
    pending_change: null,
    ...overrides,
  };
}

export function createMockApi(): ApiClient {
  let snapshot = mockSnapshot('awaiting_user', {
    missing_fields: ['objective.riskProfileCategory', 'objective.investmentHorizon'],
    question: 'Which risk profile and investment horizon should guide this proposal?',
    proposal: { clientName: 'Alex Morgan', status: 'draft' },
  });
  let templates: TemplateInfo[] = [
    { doc_id: 'mock-template-1', filename: 'Meridian Balanced Mandate.md', chunks: 14 },
  ];

  const wait = async (signal?: AbortSignal) => {
    await new Promise<void>((resolve, reject) => {
      const timer = window.setTimeout(resolve, 220);
      signal?.addEventListener('abort', () => {
        window.clearTimeout(timer);
        reject(new DOMException('Aborted', 'AbortError'));
      }, { once: true });
    });
  };

  const mockDraft = async ({ notesText, query }: { notesText: string; notesFiles: File[]; query?: string }, signal?: AbortSignal) => {
    await wait(signal);
    const lower = `${notesText} ${query ?? ''}`.toLowerCase();
    if (lower.includes('review')) {
      snapshot = mockSnapshot('ready_for_review', {
        issues: [{ field: 'objective.riskProfileCategory', code: 'missing', message: 'Confirm the risk profile with the adviser.', severity: 'warning' }],
        assumptions: ['The mandate type was defaulted to Discretionary.', 'The proposal uses the balanced model portfolio.'],
        evidence: { clientName: 'Alex Morgan would like a diversified long-term portfolio.' },
      });
    } else if (lower.includes('change') || lower.includes('rewrite')) {
      snapshot = mockSnapshot('ready_for_review', {
        pending_change: { field: 'introduction', original: '<p>We have pleasure in presenting this investment proposal for Alex Morgan.</p>', proposed: '<p>We are pleased to present a focused investment proposal for Alex Morgan.</p>', issues: [] },
      });
    } else {
      snapshot = mockSnapshot('awaiting_user', {
        missing_fields: ['objective.riskProfileCategory', 'objective.investmentHorizon'],
        question: 'Which risk profile and investment horizon should guide this proposal?',
      });
    }
    return snapshot;
  };

  return {
    listTemplates: async () => templates,
    uploadTemplates: async ({ files }) => {
      const added = files.map((file, index) => ({ doc_id: `mock-${Date.now()}-${index}`, filename: file.name, chunks: file.name.includes('short') ? 3 : 12 }));
      templates = [...templates, ...added];
      return added;
    },
    deleteTemplate: async (id) => { templates = templates.filter((template) => template.doc_id !== id); },
    draft: mockDraft,
    draftStream: async (input, onUpdate, signal) => {
      onUpdate({ stage: 'Extracting adviser details', snapshot: { ...snapshot, status: 'drafting' } });
      const result = await mockDraft(input, signal);
      onUpdate({ stage: result.status === 'awaiting_user' ? 'Clarification needed' : 'Ready for review', snapshot: result });
      return result;
    },
    getProposal: async () => snapshot,
    answer: async (_id, input, signal) => {
      await wait(signal);
      const proposal = makeDemoProposal();
      const risk = input.answers?.['objective.riskProfileCategory'] ?? 'Moderate';
      const horizon = input.answers?.['objective.investmentHorizon'] ?? '5 years+';
      (proposal.objective as Record<string, unknown>).riskProfileCategory = risk;
      (proposal.objective as Record<string, unknown>).investmentHorizon = horizon;
      snapshot = mockSnapshot('ready_for_review', {
        proposal,
        issues: [{ field: 'strategy.keyFigures.totalInvestment', code: 'confirm_amount', message: 'Confirm that the investment amount is still current.', severity: 'warning' }],
        assumptions: ['Mandate type was defaulted to Discretionary.', 'Fees were carried from the selected model portfolio.'],
        evidence: { 'strategy.keyFigures.totalInvestment': 'The notes refer to an initial investment amount without a platform split.' },
      });
      return snapshot;
    },
    rewrite: async () => {
      await wait();
      snapshot = mockSnapshot('ready_for_review', {
        pending_change: { field: 'introduction', original: '<p>We have pleasure in presenting this investment proposal for Alex Morgan.</p>', proposed: '<p>We are pleased to present a clear, long-term investment proposal for Alex Morgan.</p>', issues: [] },
      });
      return snapshot;
    },
    instruction: async (_id, instruction) => {
      if (instruction.toLowerCase().includes('nothing')) {
        snapshot = mockSnapshot('needs_attention', { issues: [{ field: 'needs', code: 'no_change', message: 'No safe change could be identified from that instruction.', severity: 'warning' }] });
      } else {
        snapshot = mockSnapshot('ready_for_review', { pending_change: { field: 'needs', original: '<p>The portfolio is designed around long-term capital growth.</p>', proposed: `<p>${instruction}</p>`, issues: [] } });
      }
      return snapshot;
    },
    resolveChange: async (_id, accept) => {
      await wait();
      const change = snapshot.pending_change;
      if (accept && change && snapshot.proposal) {
        const next = structuredClone(snapshot.proposal);
        const parts = change.field.split('.');
        let cursor = next;
        parts.slice(0, -1).forEach((part) => { cursor[part] = (cursor[part] as Record<string, unknown> | undefined) ?? {}; cursor = cursor[part] as Record<string, unknown>; });
        cursor[parts.at(-1) ?? change.field] = change.proposed;
        snapshot = { ...snapshot, proposal: next, pending_change: null };
      } else {
        snapshot = { ...snapshot, pending_change: null };
      }
      return snapshot;
    },
  };
}

export const isMockMode = import.meta.env.VITE_MOCK_MODE === 'true';
export const defaultApi: ApiClient = isMockMode ? createMockApi() : createApiClient();
