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
    }[];
  }[];
  done_when: string[];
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
