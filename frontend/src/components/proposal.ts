/** A change to agreed scope since the brief was last approved. */
export type ScopeChange = {
  item_id: string;
  label: string;
  kind: 'corrected' | 'answered';
  previous: string | null;
  current: string;
  evidence: string;
  changed_at: string;
  affected: { kind: 'step' | 'check'; text: string }[];
  new_scope: boolean;
};

export type Proposal = {
  generated_on: string;
  status: 'DRAFT - not approved' | 'APPROVED';
  title: string;
  original_request: string;
  vague_spans: {
    start: number;
    end: number;
    text: string;
    label: string;
    resolved: boolean;
  }[];
  requirements: {
    label: string;
    value: string;
    source: 'request' | 'answer';
    client_quote: string;
  }[];
  open_decisions: { label: string; question: string | null }[];
  plan: {
    name: string;
    steps: {
      number: number;
      title: string;
      owner: 'team' | 'client';
      agreed: string;
      client_quote: string;
      days?: number | null;
      price?: number | null;
    }[];
  }[];
  done_when: string[];
  changes?: ScopeChange[];
  estimate?: {
    currency: string;
    day_rate: number | null;
    total_days: number;
    total_price: number | null;
    total_price_text: string | null;
    weeks: string | null;
    estimated: number;
    priceable: number;
    budget_text: string | null;
    fits: boolean | null;
    over_by_text: string | null;
  } | null;
  counts: {
    words_before: number;
    words_after: number;
    confirmed: number;
    decisions: number;
    vague_found: number;
    vague_resolved: number;
  };
  final_prompt: string;
};

/** ₹1,20,000 for rupees (Indian grouping); $120,000 otherwise. */
export function formatMoney(amount: number, currency: string) {
  const locale = currency === '₹' ? 'en-IN' : 'en-US';
  return `${currency}${Math.round(amount).toLocaleString(locale)}`;
}

export function proposalDate(value: string) {
  // The server sends a calendar date (YYYY-MM-DD); format it without time zones.
  const [year, month, day] = value.split('-').map(Number);
  const months = [
    'January',
    'February',
    'March',
    'April',
    'May',
    'June',
    'July',
    'August',
    'September',
    'October',
    'November',
    'December',
  ];
  return year && month && day ? `${day} ${months[month - 1]} ${year}` : value;
}
