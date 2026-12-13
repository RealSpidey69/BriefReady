import type { Proposal } from './proposal';

/** The client's request with vague phrases marked; settled ones get a tick. */
export default function HighlightedRequest({
  proposal,
}: {
  proposal: Proposal;
}) {
  // Offsets count Unicode characters, like the server, not UTF-16 units.
  const points = Array.from(proposal.original_request);
  const parts = [];
  let cursor = 0;
  for (const span of proposal.vague_spans) {
    if (span.start < cursor || span.end > points.length) continue;
    parts.push(points.slice(cursor, span.start).join(''));
    parts.push(
      <mark
        key={span.start}
        className={span.resolved ? 'vague resolved' : 'vague'}
        title={
          span.resolved
            ? `${span.label}: settled by the client's answer`
            : `${span.label}: still vague`
        }
      >
        {points.slice(span.start, span.end).join('')}
      </mark>,
    );
    cursor = span.end;
  }
  parts.push(points.slice(cursor).join(''));
  return <p dir="auto">{parts}</p>;
}
