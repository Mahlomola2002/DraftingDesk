export type ProposalStatus =
  | 'new'
  | 'drafting'
  | 'awaiting_user'
  | 'ready_for_review'
  | 'needs_attention';

export type IssueSeverity = 'error' | 'warning';

export interface Issue {
  field: string;
  code: string;
  message: string;
  severity: IssueSeverity;
}

export interface PendingChange {
  field: string;
  original: string;
  proposed: string;
  issues: Issue[];
}

export interface ProposalSnapshot {
  proposal_id: string;
  status: ProposalStatus;
  proposal: Record<string, unknown> | null;
  missing_fields: string[];
  question: string | null;
  issues: Issue[];
  assumptions: string[];
  evidence: Record<string, string>;
  pending_change: PendingChange | null;
}

export interface TemplateInfo {
  doc_id: string;
  filename: string | null;
  chunks: number;
}

export const RISK_OPTIONS = [
  'Conservative',
  'Moderately Conservative',
  'Moderate',
  'Moderately Aggressive',
  'Aggressive',
] as const;

export const HORIZON_OPTIONS = ['1 year+', '3 years+', '5 years+'] as const;

export const REWRITE_FIELDS = [
  'introduction',
  'needs',
  'about',
  'process',
  'goalAssessment.rationale',
  'goalAssessment.strategyBullets',
  'objective.riskProfile',
  'strategy.rationale',
] as const;

export function getPath(value: Record<string, unknown> | null, path: string): unknown {
  if (!value) return undefined;
  return path.split('.').reduce<unknown>((current, key) => {
    if (!current || typeof current !== 'object') return undefined;
    return (current as Record<string, unknown>)[key];
  }, value);
}

export function fieldLabel(path: string): string {
  const last = path.split('.').at(-1) ?? path;
  return last
    .replace(/([a-z])([A-Z])/g, '$1 $2')
    .replace(/^./, (letter) => letter.toUpperCase());
}

export function makeDemoProposal(): Record<string, unknown> {
  return {
    clientName: 'Alex Morgan',
    clientEmail: 'alex.morgan@example.test',
    introGreetTo: 'client',
    applyModel: 'balanced',
    introduction:
      '<p>We have pleasure in presenting this investment proposal for Alex Morgan.</p>',
    needs:
      '<p>The portfolio is designed around long-term capital growth with a measured income need.</p>',
    goalAssessment: {
      clientType: 'Individual',
      mandateType: 'Discretionary',
      currency: 'ZAR',
      rationale: '<p>A diversified approach supports the stated objectives.</p>',
      strategyBullets: '<ul><li>Keep the portfolio diversified</li><li>Review annually</li></ul>',
    },
    objective: {
      riskProfileCategory: 'Moderate',
      investmentHorizon: '5 years+',
      riskProfile: '<p>A moderate risk profile is appropriate for the stated horizon.</p>',
    },
    strategy: {
      keyFigures: { totalInvestment: '2500000' },
      rationale: '<p>The balanced allocation combines growth assets with stabilisers.</p>',
    },
    status: 'draft',
  };
}
