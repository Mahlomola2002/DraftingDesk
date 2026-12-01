import { useCallback, useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { ApiError, defaultApi, isMockMode, type ApiClient, type ProposalStreamUpdate } from './api';
import {
  fieldLabel,
  getPath,
  HORIZON_OPTIONS,
  REWRITE_FIELDS,
  RISK_OPTIONS,
  type Issue,
  type PendingChange,
  type ProposalSnapshot,
  type ProposalStatus,
  type TemplateInfo,
} from './types';

type View = 'home' | 'templates' | 'workspace';
type LoadingState = { label: string; startedAt: number; controller: AbortController };
type RetryAction = (() => void) | null;
type SelectionPopover = { top: number; left: number; fieldPath: string; selectedText: string };

const NAV_ITEMS: { id: View; label: string; icon: string }[] = [
  { id: 'home', label: 'Draft desk', icon: '✦' },
  { id: 'templates', label: 'Template library', icon: '▤' },
];

function savedProposalId(): string | null {
  try {
    const fromHash = new URLSearchParams(window.location.hash.replace(/^#/, '')).get('proposal');
    return fromHash || window.localStorage.getItem('meridian-proposal-id');
  } catch {
    return null;
  }
}

function formatElapsed(startedAt: number, now: number): string {
  const seconds = Math.max(0, Math.floor((now - startedAt) / 1000));
  const minutes = Math.floor(seconds / 60);
  return `${minutes}:${String(seconds % 60).padStart(2, '0')}`;
}

function formatStatus(status: ProposalStatus): string {
  return {
    new: 'New',
    drafting: 'Drafting',
    awaiting_user: 'Waiting for adviser',
    ready_for_review: 'Ready for review',
    needs_attention: 'Needs attention',
  }[status];
}

export default function App({ apiClient = defaultApi }: { apiClient?: ApiClient }) {
  const [view, setView] = useState<View>(() => (savedProposalId() ? 'workspace' : 'home'));
  const [snapshot, setSnapshot] = useState<ProposalSnapshot | null>(null);
  const [templates, setTemplates] = useState<TemplateInfo[]>([]);
  const [loading, setLoading] = useState<LoadingState | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [retryAction, setRetryAction] = useState<RetryAction>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [reply, setReply] = useState('');
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [instruction, setInstruction] = useState('');
  const [rewriteInstruction, setRewriteInstruction] = useState('');
  const [selectionPopover, setSelectionPopover] = useState<SelectionPopover | null>(null);
  const [toolReady, setToolReady] = useState(false);
  const [toolLoaded, setToolLoaded] = useState(false);
  const [pendingToolProposal, setPendingToolProposal] = useState<Record<string, unknown> | null>(null);
  const [reloadPrompt, setReloadPrompt] = useState(false);
  const [now, setNow] = useState(() => Date.now());
  const [templatesLoaded, setTemplatesLoaded] = useState(false);
  const resumed = useRef(false);
  const appliedProposal = useRef('');
  const frameRef = useRef<HTMLIFrameElement>(null);

  const applySnapshot = useCallback((next: ProposalSnapshot) => {
    setSnapshot(next);
    setView('workspace');
    setError(null);
    setSelectionPopover(null);
    try {
      window.localStorage.setItem('meridian-proposal-id', next.proposal_id);
      window.history.replaceState(null, '', `#proposal=${encodeURIComponent(next.proposal_id)}`);
    } catch {
      // Storage is optional; the proposal remains usable in memory.
    }
  }, []);

  const runRequest = useCallback(async <T,>(
    label: string,
    task: (signal: AbortSignal) => Promise<T>,
    onSuccess: (result: T) => void,
  ) => {
    const controller = new AbortController();
    const startedAt = Date.now();
    setLoading({ label, startedAt, controller });
    setError(null);
    setRetryAction(null);
    try {
      const result = await task(controller.signal);
      onSuccess(result);
    } catch (caught) {
      if (controller.signal.aborted || (caught instanceof DOMException && caught.name === 'AbortError')) return;
      const nextError = caught instanceof ApiError
        ? caught
        : new ApiError(0, 'The request failed unexpectedly. Please retry.');
      setError(nextError);
      setRetryAction(() => () => { void runRequest(label, task, onSuccess); });
    } finally {
      setLoading((current) => current?.controller === controller ? null : current);
    }
  }, []);

  useEffect(() => {
    if (!loading) return undefined;
    const id = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [loading]);

  useEffect(() => {
    const id = savedProposalId();
    if (!id || resumed.current) return;
    resumed.current = true;
    void runRequest('Resuming saved proposal', (signal) => apiClient.getProposal(id, signal), applySnapshot);
  }, [apiClient, applySnapshot, runRequest]);

  useEffect(() => {
    if (view !== 'templates' || templatesLoaded) return;
    void runRequest('Loading template library', (signal) => apiClient.listTemplates(signal), (next) => {
      setTemplates(next);
      setTemplatesLoaded(true);
    });
  }, [apiClient, runRequest, templatesLoaded, view]);

  const loadProposalIntoTool = useCallback((proposal: Record<string, unknown>, isReload = false) => {
    const target = frameRef.current?.contentWindow as (Window & { loadProposal?: (value: Record<string, unknown>) => string }) | null;
    if (!target?.loadProposal) {
      setToast('The proposal editor is still loading. Try again in a moment.');
      return;
    }
    try {
      target.loadProposal(proposal);
      appliedProposal.current = JSON.stringify(proposal);
      setToolLoaded(true);
      setPendingToolProposal(null);
      setReloadPrompt(false);
      if (isReload) setToast('The editor was refreshed with the accepted backend change.');
    } catch {
      setToast('The proposal editor could not load this draft.');
    }
  }, []);

  useEffect(() => {
    if (!toolReady || !snapshot?.proposal) return;
    const serialized = JSON.stringify(snapshot.proposal);
    if (serialized === appliedProposal.current) return;
    if (!toolLoaded) {
      loadProposalIntoTool(snapshot.proposal);
    } else {
      setPendingToolProposal(snapshot.proposal);
      setReloadPrompt(true);
    }
  }, [loadProposalIntoTool, snapshot, toolLoaded, toolReady]);

  useEffect(() => {
    const frame = frameRef.current;
    const documentInFrame = frame?.contentDocument;
    if (!toolReady || !frame || !documentInFrame) return undefined;
    const onSelection = () => {
      const selection = documentInFrame.getSelection();
      const selectedText = selection?.toString().trim() ?? '';
      if (!selection || !selectedText || selection.rangeCount === 0) {
        setSelectionPopover(null);
        return;
      }
      const node = selection.anchorNode;
      const element = node?.nodeType === 1 ? node as Element : node?.parentElement;
      const editor = element?.closest('.rt-field-editor[data-field]') as HTMLElement | null;
      const fieldPath = editor?.dataset.field ?? '';
      if (!editor || !REWRITE_FIELDS.includes(fieldPath as (typeof REWRITE_FIELDS)[number])) {
        setSelectionPopover(null);
        return;
      }
      const range = selection.getRangeAt(0);
      const rangeRect = range.getBoundingClientRect();
      const frameRect = frame.getBoundingClientRect();
      setSelectionPopover({
        top: Math.min(window.innerHeight - 160, frameRect.top + rangeRect.bottom + 8),
        left: Math.max(16, Math.min(window.innerWidth - 360, frameRect.left + rangeRect.left)),
        fieldPath,
        selectedText,
      });
    };
    documentInFrame.addEventListener('selectionchange', onSelection);
    documentInFrame.addEventListener('mouseup', onSelection);
    return () => {
      documentInFrame.removeEventListener('selectionchange', onSelection);
      documentInFrame.removeEventListener('mouseup', onSelection);
    };
  }, [toolReady]);

  useEffect(() => {
    if (!toast) return undefined;
    const id = window.setTimeout(() => setToast(null), 4500);
    return () => window.clearTimeout(id);
  }, [toast]);

  const cancelRequest = () => {
    loading?.controller.abort();
    setLoading(null);
    setToast('Request cancelled. No partial result was applied.');
  };

  const startDraft = (input: { notesText: string; notesFiles: File[]; query: string }) => {
    void runRequest('Drafting investment proposal', (signal) => apiClient.draftStream(input, (update: ProposalStreamUpdate) => {
      applySnapshot(update.snapshot);
      setLoading((current) => current ? { ...current, label: update.stage } : current);
    }, signal), applySnapshot);
  };

  const submitAnswer = () => {
    if (!snapshot) return;
    const structuredAnswers = Object.fromEntries(Object.entries(answers).filter(([, value]) => value.trim()));
    if (!reply.trim() && Object.keys(structuredAnswers).length === 0) {
      setToast('Add a reply or complete at least one answer before continuing.');
      return;
    }
    void runRequest('Continuing after adviser clarification', (signal) => apiClient.answer(snapshot.proposal_id, {
      reply: reply.trim() || undefined,
      answers: Object.keys(structuredAnswers).length ? structuredAnswers : undefined,
    }, signal), applySnapshot);
    setReply('');
    setAnswers({});
  };

  const requestRewrite = (fieldPath: string, selectedText: string) => {
    if (!snapshot) return;
    void runRequest('Preparing AI rewrite', (signal) => apiClient.rewrite(snapshot.proposal_id, {
      field_path: fieldPath,
      selected_text: selectedText,
      instruction: rewriteInstruction.trim() || undefined,
    }, signal), applySnapshot);
    setRewriteInstruction('');
    setSelectionPopover(null);
  };

  const sendInstruction = () => {
    if (!snapshot || !instruction.trim()) return;
    if (toolLoaded && !window.confirm('This instruction may produce a full redraft. If you edited the proposal directly, those edits may be replaced after you confirm the backend result. Continue?')) return;
    void runRequest('Applying Ask AI instruction', (signal) => apiClient.instruction(snapshot.proposal_id, instruction.trim(), signal), applySnapshot);
    setInstruction('');
  };

  const resolveChange = (accept: boolean) => {
    if (!snapshot) return;
    void runRequest(accept ? 'Accepting AI change' : 'Rejecting AI change', (signal) => apiClient.resolveChange(snapshot.proposal_id, accept, signal), applySnapshot);
  };

  const focusField = (path: string) => {
    const documentInFrame = frameRef.current?.contentDocument;
    const match = Array.from(documentInFrame?.querySelectorAll('[data-field]') ?? [])
      .find((element) => element.getAttribute('data-field') === path) as HTMLElement | undefined;
    if (match) {
      match.scrollIntoView({ behavior: 'smooth', block: 'center' });
      match.focus();
      setToast(`${fieldLabel(path)} focused in the proposal editor.`);
    } else {
      setToast('That issue does not map to a visible editor field.');
    }
  };

  const uploadTemplates = (input: Parameters<TemplateLibraryProps['onUpload']>[0]) => {
    void runRequest('Indexing template files', (signal) => apiClient.uploadTemplates(input, signal), (added) => {
      setTemplates((current) => [...added, ...current]);
      setTemplatesLoaded(true);
    });
  };

  const deleteTemplate = (id: string) => {
    if (!window.confirm('Delete this template from the retrieval library?')) return;
    void runRequest('Removing template', (signal) => apiClient.deleteTemplate(id, signal), () => {
      setTemplates((current) => current.filter((template) => template.doc_id !== id));
    });
  };

  const clearError = () => {
    setError(null);
    setRetryAction(null);
  };

  const workspaceTitle = snapshot?.proposal && typeof snapshot.proposal.clientName === 'string'
    ? snapshot.proposal.clientName
    : 'New proposal';

  return (
    <div className="app-shell">
      <aside className="sidebar" aria-label="Primary navigation">
        <div className="brand-lockup">
          <div className="brand-mark" aria-hidden="true">M</div>
          <div>
            <div className="brand-name">Meridian</div>
            <div className="brand-subtitle">Drafting desk</div>
          </div>
        </div>
        <div className="sidebar-rule" />
        <nav className="nav-stack">
          {NAV_ITEMS.map((item) => (
            <button key={item.id} className={`nav-item ${view === item.id ? 'active' : ''}`} onClick={() => setView(item.id)}>
              <span className="nav-icon" aria-hidden="true">{item.icon}</span>{item.label}
            </button>
          ))}
          {snapshot && (
            <button className={`nav-item ${view === 'workspace' ? 'active' : ''}`} onClick={() => setView('workspace')}>
              <span className="nav-icon" aria-hidden="true">◈</span>Current proposal
            </button>
          )}
        </nav>
        <div className="sidebar-spacer" />
        <div className="sidebar-note">
          <span className="eyebrow">Adviser workspace</span>
          <p>Private drafting tools for considered client conversations.</p>
        </div>
      </aside>

      <main className="main-canvas">
        <div className="topbar">
          <div className="breadcrumb"><span>Meridian Wealth</span><span className="breadcrumb-dot">/</span><span>{view === 'templates' ? 'Template library' : view === 'workspace' ? workspaceTitle : 'Draft desk'}</span></div>
          <div className="topbar-actions">
            {isMockMode && <span className="mode-pill"><span className="mode-dot" />Mock mode</span>}
            <span className="user-chip"><span className="avatar">AD</span>Adviser desk</span>
          </div>
        </div>

        <div className="compliance-banner" role="note">
          <span className="banner-icon" aria-hidden="true">!</span>
          <span><strong>AI-generated draft.</strong> Adviser review is required before this goes to a client.</span>
        </div>

        {error && (
          <div className="error-banner" role="alert">
            <div><strong>{error.status === 0 ? 'Connection issue' : 'Request could not be completed'}</strong><p>{error.message}</p></div>
            <div className="error-actions">
              {retryAction && <button className="button button-light" onClick={retryAction}>Retry</button>}
              <button className="icon-button" aria-label="Dismiss error" onClick={clearError}>×</button>
            </div>
          </div>
        )}

        {view === 'home' && (
          <HomeView onDraft={startDraft} onTemplates={() => setView('templates')} />
        )}
        {view === 'templates' && (
          <TemplateLibrary templates={templates} loading={loading?.label === 'Loading template library'} onUpload={uploadTemplates} onDelete={deleteTemplate} />
        )}
        {view === 'workspace' && (
          <WorkspaceView
            snapshot={snapshot}
            loading={loading}
            now={now}
            onCancel={cancelRequest}
            onDraft={startDraft}
            reply={reply}
            setReply={setReply}
            answers={answers}
            setAnswers={setAnswers}
            onAnswer={submitAnswer}
            instruction={instruction}
            setInstruction={setInstruction}
            onInstruction={sendInstruction}
            onFocus={focusField}
            onResolveChange={resolveChange}
            onRewrite={requestRewrite}
            frameRef={frameRef}
            onToolReady={() => {
              setToolReady(true);
              setToolLoaded(false);
              appliedProposal.current = '';
              setPendingToolProposal(null);
              setReloadPrompt(false);
            }}
            reloadPrompt={reloadPrompt}
            pendingToolProposal={pendingToolProposal}
            onApplyTool={() => pendingToolProposal && loadProposalIntoTool(pendingToolProposal, true)}
            selectionPopover={selectionPopover}
            rewriteInstruction={rewriteInstruction}
            setRewriteInstruction={setRewriteInstruction}
          />
        )}
      </main>

      {toast && <div className="toast" role="status">{toast}</div>}
    </div>
  );
}

function HomeView({ onDraft, onTemplates }: { onDraft: (input: { notesText: string; notesFiles: File[]; query: string }) => void; onTemplates: () => void }) {
  return (
    <div className="page-content">
      <section className="hero-block">
        <div>
          <span className="eyebrow">Draft desk</span>
          <h1>Prepare a first draft.</h1>
          <p className="hero-copy">Notes in. Review out.</p>
        </div>
      </section>
      <div className="content-grid home-grid">
        <NewProposalForm onSubmit={onDraft} />
        <aside className="side-stack">
          <section className="card library-teaser">
            <div className="section-heading compact-heading"><div><span className="eyebrow">Grounding</span><h3>House style</h3></div><span className="mini-icon">▤</span></div>
            <p>Use approved wording in every draft.</p>
            <button className="button button-secondary full-button" onClick={onTemplates}>Manage templates</button>
          </section>
        </aside>
      </div>
    </div>
  );
}

function NewProposalForm({ onSubmit }: { onSubmit: (input: { notesText: string; notesFiles: File[]; query: string }) => void }) {
  const [notes, setNotes] = useState('');
  const [query, setQuery] = useState('');
  const [files, setFiles] = useState<File[]>([]);
  const hasInput = notes.trim().length > 0 || files.length > 0;
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (hasInput) onSubmit({ notesText: notes, notesFiles: files, query });
  };
  return (
    <section className="card draft-card">
      <div className="section-heading"><div><span className="eyebrow">New draft</span><h2>Start a proposal.</h2></div></div>
      <p className="card-intro">Paste adviser notes or add a file.</p>
      <form onSubmit={submit}>
        <label className="field-label" htmlFor="notes">Adviser notes</label>
        <textarea id="notes" className="textarea large-textarea" value={notes} onChange={(event) => setNotes(event.target.value)} placeholder="Client goals, time horizon, risk conversation, amounts, preferences…" />
        <div className="field-row split-fields">
          <div className="field-group"><label className="field-label" htmlFor="notes-files">Supporting notes</label><label className="file-drop" htmlFor="notes-files"><span className="upload-icon">↑</span><span><strong>{files.length ? `${files.length} file${files.length === 1 ? '' : 's'} selected` : 'Choose files'}</strong><small>.txt, .md, .pdf or .docx</small></span></label><input id="notes-files" className="sr-only" type="file" multiple accept=".txt,.md,.pdf,.docx" onChange={(event) => setFiles(Array.from(event.target.files ?? []))} /></div>
          <div className="field-group"><label className="field-label" htmlFor="query">Optional drafting direction</label><input id="query" className="text-input" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="e.g. make it income focused" /><small className="field-help">A direction for the first pass, not a final instruction.</small></div>
        </div>
        <div className="form-footer"><span className="form-note">Long-running requests can take several minutes.</span><button className="button button-primary" disabled={!hasInput}>Draft proposal <span aria-hidden="true">→</span></button></div>
      </form>
    </section>
  );
}

interface TemplateLibraryProps {
  templates: TemplateInfo[];
  loading: boolean;
  onUpload: (input: { files: File[]; clientType?: string; mandateType?: string; currency?: string; clientNames?: string }) => void;
  onDelete: (id: string) => void;
}

function TemplateLibrary({ templates, loading, onUpload, onDelete }: TemplateLibraryProps) {
  const [files, setFiles] = useState<File[]>([]);
  const [clientType, setClientType] = useState('');
  const [mandateType, setMandateType] = useState('');
  const [currency, setCurrency] = useState('');
  const [clientNames, setClientNames] = useState('');
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!files.length) return;
    onUpload({ files, clientType: clientType || undefined, mandateType: mandateType || undefined, currency: currency || undefined, clientNames: clientNames || undefined });
    setFiles([]);
  };
  return (
    <div className="page-content">
      <section className="page-heading"><div><span className="eyebrow">Grounding library</span><h1>Approved wording, close at hand.</h1><p>Index firm templates for retrieval. Client names can be masked before chunks are stored.</p></div><div className="heading-count"><strong>{templates.length}</strong><span>indexed {templates.length === 1 ? 'template' : 'templates'}</span></div></section>
      <div className="content-grid library-grid">
        <section className="card upload-card"><div className="section-heading"><div><span className="eyebrow">Add source material</span><h2>Upload templates</h2></div><span className="step-number">01</span></div><p className="card-intro">Add one or more approved proposals, mandate guides, or house-style notes.</p><form onSubmit={submit}><label className="file-drop file-drop-large" htmlFor="template-files"><span className="upload-icon">↑</span><span><strong>{files.length ? `${files.length} file${files.length === 1 ? '' : 's'} ready to index` : 'Choose template files'}</strong><small>Multiple files supported</small></span></label><input id="template-files" className="sr-only" type="file" multiple accept=".txt,.md,.pdf,.docx" onChange={(event) => setFiles(Array.from(event.target.files ?? []))} /><div className="field-row"><div className="field-group"><label className="field-label" htmlFor="client-type">Client type</label><input id="client-type" className="text-input" value={clientType} onChange={(event) => setClientType(event.target.value)} placeholder="e.g. Individual" /></div><div className="field-group"><label className="field-label" htmlFor="mandate-type">Mandate type</label><input id="mandate-type" className="text-input" value={mandateType} onChange={(event) => setMandateType(event.target.value)} placeholder="e.g. Discretionary" /></div></div><div className="field-row"><div className="field-group"><label className="field-label" htmlFor="template-currency">Currency</label><input id="template-currency" className="text-input" value={currency} onChange={(event) => setCurrency(event.target.value)} placeholder="e.g. ZAR" /></div><div className="field-group"><label className="field-label" htmlFor="client-names">Names to mask</label><input id="client-names" className="text-input" value={clientNames} onChange={(event) => setClientNames(event.target.value)} placeholder="Comma-separated names" /></div></div><div className="form-footer"><span className="form-note">Files are parsed and chunked by the backend.</span><button className="button button-primary" disabled={!files.length || loading}>{loading ? 'Indexing…' : 'Index templates'}</button></div></form></section>
        <section className="card indexed-card"><div className="section-heading"><div><span className="eyebrow">Available to retrieval</span><h2>Indexed templates</h2></div><span className="step-number">02</span></div>{templates.length === 0 ? <EmptyState title="No templates yet" copy="Upload your firm’s approved wording to ground future drafts." /> : <div className="template-list">{templates.map((template) => <div className="template-row" key={template.doc_id}><div className="template-icon">▤</div><div className="template-meta"><strong>{template.filename || 'Unnamed file'}</strong><span>{template.chunks} chunks {template.chunks < 6 && <em className="inline-warning">Low coverage</em>}</span>{template.chunks < 6 && <small>This file produced fewer than 6 chunks; retrieval may be thin.</small>}</div><button className="icon-button danger" onClick={() => onDelete(template.doc_id)} aria-label={`Delete ${template.filename || 'template'}`}>×</button></div>)}</div>}</section>
      </div>
    </div>
  );
}

interface WorkspaceViewProps {
  snapshot: ProposalSnapshot | null;
  loading: LoadingState | null;
  now: number;
  onCancel: () => void;
  onDraft: (input: { notesText: string; notesFiles: File[]; query: string }) => void;
  reply: string;
  setReply: (value: string) => void;
  answers: Record<string, string>;
  setAnswers: (value: Record<string, string>) => void;
  onAnswer: () => void;
  instruction: string;
  setInstruction: (value: string) => void;
  onInstruction: () => void;
  onFocus: (path: string) => void;
  onResolveChange: (accept: boolean) => void;
  onRewrite: (fieldPath: string, selectedText: string) => void;
  frameRef: React.RefObject<HTMLIFrameElement | null>;
  onToolReady: () => void;
  reloadPrompt: boolean;
  pendingToolProposal: Record<string, unknown> | null;
  onApplyTool: () => void;
  selectionPopover: SelectionPopover | null;
  rewriteInstruction: string;
  setRewriteInstruction: (value: string) => void;
}

function WorkspaceView(props: WorkspaceViewProps) {
  const { snapshot, loading, now, onCancel, onDraft, reply, setReply, answers, setAnswers, onAnswer, instruction, setInstruction, onInstruction, onFocus, onResolveChange, onRewrite, frameRef, onToolReady, reloadPrompt, pendingToolProposal, onApplyTool, selectionPopover, rewriteInstruction, setRewriteInstruction } = props;
  if (!snapshot) return <div className="page-content"><section className="empty-workspace card"><span className="eyebrow">Proposal workspace</span><h1>Nothing in progress yet.</h1><p>Start a new draft from adviser notes to open a live proposal workspace.</p><NewProposalForm onSubmit={onDraft} /></section></div>;
  return <div className="page-content workspace-content"><section className="workspace-heading"><div><span className="eyebrow">Current proposal</span><h1>{typeof snapshot.proposal?.clientName === 'string' ? snapshot.proposal.clientName : 'Untitled proposal'}</h1><div className="workspace-meta"><StatusBadge status={snapshot.status} /><span>#{snapshot.proposal_id}</span></div></div></section>{loading && <ProgressCard loading={loading} now={now} onCancel={onCancel} />}{snapshot.status === 'awaiting_user' ? <ClarificationPanel snapshot={snapshot} reply={reply} setReply={setReply} answers={answers} setAnswers={setAnswers} onSubmit={onAnswer} /> : snapshot.status === 'drafting' || snapshot.status === 'new' ? <DraftingPlaceholder stage={loading?.label} /> : <ReviewWorkspace snapshot={snapshot} onFocus={onFocus} onResolveChange={onResolveChange} onRewrite={onRewrite} frameRef={frameRef} onToolReady={onToolReady} reloadPrompt={reloadPrompt} pendingToolProposal={pendingToolProposal} onApplyTool={onApplyTool} selectionPopover={selectionPopover} rewriteInstruction={rewriteInstruction} setRewriteInstruction={setRewriteInstruction} onInstruction={onInstruction} instruction={instruction} setInstruction={setInstruction} />}</div>;
}

function ProgressCard({ loading, now, onCancel }: { loading: LoadingState; now: number; onCancel: () => void }) {
  return <section className="progress-card" aria-live="polite"><div className="progress-pulse"><span /><span /><span /></div><div className="progress-copy"><strong>{loading.label}</strong><p>This may take a few minutes.</p><span className="elapsed">Elapsed {formatElapsed(loading.startedAt, now)}</span></div><button className="button button-light" onClick={onCancel}>Cancel</button></section>;
}

function DraftingPlaceholder({ stage }: { stage?: string }) {
  return <section className="card drafting-placeholder"><span className="eyebrow">Live draft</span><h2>{stage || 'Building the proposal'}</h2><p>The editor will appear when the draft is ready.</p></section>;
}

function ClarificationPanel({ snapshot, reply, setReply, answers, setAnswers, onSubmit }: { snapshot: ProposalSnapshot; reply: string; setReply: (value: string) => void; answers: Record<string, string>; setAnswers: (value: Record<string, string>) => void; onSubmit: () => void }) {
  return <section className="card clarification-card"><div className="section-heading"><div><span className="eyebrow">Clarification</span><h2>We need your input.</h2></div><span className="status-orb waiting" aria-hidden="true">?</span></div><div className="question-box"><p>{snapshot.question || 'Please provide the missing context.'}</p></div><div className="clarification-fields"><div className="field-group"><label className="field-label" htmlFor="clarification-reply">Reply</label><textarea id="clarification-reply" className="textarea" value={reply} onChange={(event) => setReply(event.target.value)} placeholder="Add context or a correction…" /></div>{snapshot.missing_fields.length > 0 && <div className="structured-answers"><span className="field-label">Missing fields</span>{snapshot.missing_fields.map((path) => <AnswerField key={path} path={path} value={answers[path] ?? ''} onChange={(value) => setAnswers({ ...answers, [path]: value })} />)}</div>}</div><div className="form-footer"><span className="form-note">You can answer in more than one round.</span><button className="button button-primary" onClick={onSubmit}>Continue <span aria-hidden="true">→</span></button></div></section>;
}

function AnswerField({ path, value, onChange }: { path: string; value: string; onChange: (value: string) => void }) {
  const isRisk = path === 'objective.riskProfileCategory';
  const isHorizon = path === 'objective.investmentHorizon';
  const options = isRisk ? RISK_OPTIONS : isHorizon ? HORIZON_OPTIONS : null;
  return <div className="answer-field"><label className="field-label" htmlFor={`answer-${path}`}>{fieldLabel(path)}</label>{options ? <select id={`answer-${path}`} className="text-input" value={value} onChange={(event) => onChange(event.target.value)}><option value="">Select {fieldLabel(path).toLowerCase()}</option>{options.map((option) => <option value={option} key={option}>{option}</option>)}</select> : <input id={`answer-${path}`} className="text-input" value={value} onChange={(event) => onChange(event.target.value)} placeholder={`Enter ${fieldLabel(path).toLowerCase()}`} />}</div>;
}

function ReviewWorkspace({ snapshot, onFocus, onResolveChange, onRewrite, frameRef, onToolReady, reloadPrompt, pendingToolProposal, onApplyTool, selectionPopover, rewriteInstruction, setRewriteInstruction, onInstruction, instruction, setInstruction }: { snapshot: ProposalSnapshot; onFocus: (path: string) => void; onResolveChange: (accept: boolean) => void; onRewrite: (fieldPath: string, selectedText: string) => void; frameRef: React.RefObject<HTMLIFrameElement | null>; onToolReady: () => void; reloadPrompt: boolean; pendingToolProposal: Record<string, unknown> | null; onApplyTool: () => void; selectionPopover: SelectionPopover | null; rewriteInstruction: string; setRewriteInstruction: (value: string) => void; onInstruction: () => void; instruction: string; setInstruction: (value: string) => void }) {
  return <div className="review-layout"><section className="editor-panel"><div className="panel-heading"><div><span className="eyebrow">Editor</span><h2>Proposal</h2></div><span className="editor-note">Select text to rewrite</span></div>{reloadPrompt && pendingToolProposal && <div className="reload-warning" role="alert"><div><strong>Change ready</strong><p>Refreshing may overwrite direct edits.</p></div><button className="button button-primary" onClick={onApplyTool}>Refresh editor</button></div>}<div className="tool-frame-wrap"><iframe ref={frameRef} className="tool-frame" title="Meridian proposal editor" src="/proposal-tool.html" onLoad={onToolReady} /></div>{selectionPopover && <div className="rewrite-popover" style={{ top: selectionPopover.top, left: selectionPopover.left }}><div className="popover-kicker">Rewrite {fieldLabel(selectionPopover.fieldPath)}</div><input className="text-input" autoFocus value={rewriteInstruction} onChange={(event) => setRewriteInstruction(event.target.value)} placeholder="Optional direction" /><button className="button button-primary full-button" onMouseDown={(event) => event.preventDefault()} onClick={() => onRewrite(selectionPopover.fieldPath, selectionPopover.selectedText)}>Rewrite selection</button></div>}</section><ReviewPanel snapshot={snapshot} onFocus={onFocus} onResolveChange={onResolveChange} onRewrite={onRewrite} onInstruction={onInstruction} instruction={instruction} setInstruction={setInstruction} /></div>;
}

function ReviewPanel({ snapshot, onFocus, onResolveChange, onRewrite, onInstruction, instruction, setInstruction }: { snapshot: ProposalSnapshot; onFocus: (path: string) => void; onResolveChange: (accept: boolean) => void; onRewrite: (fieldPath: string, selectedText: string) => void; onInstruction: () => void; instruction: string; setInstruction: (value: string) => void }) {
  const errors = snapshot.issues.filter((issue) => issue.severity === 'error');
  const warnings = snapshot.issues.filter((issue) => issue.severity === 'warning');
  return <aside className="review-panel"><div className="card review-card"><div className="section-heading compact-heading"><div><span className="eyebrow">Review</span><h2>Proposal review</h2></div><StatusBadge status={snapshot.status} /></div><div className="review-rule" /><IssueGroup title="Errors" issues={errors} onFocus={onFocus} empty="None" tone="error" /><IssueGroup title="Warnings" issues={warnings} onFocus={onFocus} empty="None" tone="warning" /><div className="review-section"><span className="eyebrow">Assumptions</span>{snapshot.assumptions.length ? <ul className="clean-list">{snapshot.assumptions.map((assumption) => <li key={assumption}><span className="list-mark">•</span>{assumption}</li>)}</ul> : <p className="muted-copy">None</p>}</div><div className="review-section"><span className="eyebrow">Evidence</span>{Object.keys(snapshot.evidence).length ? <div className="evidence-list">{Object.entries(snapshot.evidence).map(([field, quote]) => <details key={field}><summary>{fieldLabel(field)}</summary><blockquote>{quote}</blockquote></details>)}</div> : <p className="muted-copy">None</p>}</div></div><div className="card rewrite-card"><span className="eyebrow">AI tools</span><h3>Rewrite a field</h3><details className="field-tools"><summary>Select a prose field</summary><div className="rewrite-field-list">{REWRITE_FIELDS.map((field) => <button key={field} className="field-rewrite-button" onClick={() => onRewrite(field, String(getPath(snapshot.proposal, field) ?? ''))}><span>{fieldLabel(field)}</span><span aria-hidden="true">↗</span></button>)}</div></details></div><div className="card ask-card"><span className="eyebrow">AI instruction</span><h3>Ask AI</h3><textarea className="textarea" value={instruction} onChange={(event) => setInstruction(event.target.value)} placeholder="Describe a change…" /><button className="button button-secondary full-button" disabled={!instruction.trim()} onClick={onInstruction}>Send</button></div>{snapshot.pending_change && <ChangeCard change={snapshot.pending_change} onResolveChange={onResolveChange} />}</aside>;
}

function IssueGroup({ title, issues, onFocus, empty, tone }: { title: string; issues: Issue[]; onFocus: (path: string) => void; empty: string; tone: string }) {
  return <div className={`issue-group ${tone}`}><div className="issue-group-heading"><span>{title}</span><strong>{issues.length}</strong></div>{issues.length ? <div className="issue-list">{issues.map((issue, index) => <button className="issue-row" key={`${issue.field}-${index}`} onClick={() => onFocus(issue.field)}><span className="issue-symbol" aria-hidden="true">{tone === 'error' ? '!' : '○'}</span><span><strong>{fieldLabel(issue.field)}</strong><small>{issue.message}</small></span><span className="issue-arrow" aria-hidden="true">→</span></button>)}</div> : <p className="empty-issue">{empty}</p>}</div>;
}

function ChangeCard({ change, onResolveChange }: { change: PendingChange; onResolveChange: (accept: boolean) => void }) {
  return <section className="card change-card"><div className="section-heading compact-heading"><div><span className="eyebrow">Pending change</span><h3>{fieldLabel(change.field)}</h3></div><span className="change-mark">Δ</span></div><p className="change-intro">Check the diff, then choose.</p><WordDiff original={change.original} proposed={change.proposed} />{change.issues.length > 0 && <div className="change-issues">{change.issues.map((issue) => <p key={issue.message}><strong>{issue.severity}</strong> {issue.message}</p>)}</div>}<div className="change-actions"><button className="button button-light" onClick={() => onResolveChange(false)}>Reject</button><button className="button button-primary" onClick={() => onResolveChange(true)}>Accept</button></div></section>;
}

type DiffToken = { kind: 'same' | 'removed' | 'added'; text: string };
function WordDiff({ original, proposed }: { original: string; proposed: string }) {
  const a = original.split(/(\s+)/).filter(Boolean);
  const b = proposed.split(/(\s+)/).filter(Boolean);
  const dp: number[][] = Array.from({ length: a.length + 1 }, () => Array(b.length + 1).fill(0));
  for (let i = a.length - 1; i >= 0; i -= 1) for (let j = b.length - 1; j >= 0; j -= 1) dp[i][j] = a[i] === b[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
  const tokens: DiffToken[] = [];
  let i = 0; let j = 0;
  while (i < a.length && j < b.length) {
    if (a[i] === b[j]) { tokens.push({ kind: 'same', text: a[i] }); i += 1; j += 1; }
    else if (dp[i + 1][j] >= dp[i][j + 1]) { tokens.push({ kind: 'removed', text: a[i] }); i += 1; }
    else { tokens.push({ kind: 'added', text: b[j] }); j += 1; }
  }
  while (i < a.length) tokens.push({ kind: 'removed', text: a[i++] });
  while (j < b.length) tokens.push({ kind: 'added', text: b[j++] });
  return <div className="word-diff" aria-label="Word-level change diff">{tokens.map((token, index) => token.kind === 'removed' ? <del key={index}>{token.text}</del> : token.kind === 'added' ? <ins key={index}>{token.text}</ins> : <span key={index}>{token.text}</span>)}</div>;
}

function StatusBadge({ status }: { status: ProposalStatus }) {
  return <span className={`status-badge status-${status}`}><span className="status-dot" />{formatStatus(status)}</span>;
}

function EmptyState({ title, copy }: { title: string; copy: string }) {
  return <div className="empty-state"><span className="empty-symbol">◌</span><strong>{title}</strong><p>{copy}</p></div>;
}
