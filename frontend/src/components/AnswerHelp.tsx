export type AnswerCheck = {
  specific: boolean;
  reason: string | null;
  message: string | null;
  needs: string | null;
  suggestions: string[];
};

/** Explains why an answer is vague and offers specific answers to pick. */
export default function AnswerHelp({
  check,
  disabled,
  keepLabel,
  note,
  onPick,
  onKeep,
}: {
  check: AnswerCheck;
  disabled: boolean;
  keepLabel?: string;
  note: string;
  onPick: (text: string) => void;
  onKeep?: () => void;
}) {
  return (
    <div
      className="answer-help"
      role="group"
      aria-label="Make this answer specific"
    >
      <p>
        <strong>⚠ This is vague:</strong> {check.message}
        {check.needs && <> Add {check.needs}.</>}
      </p>
      {!!check.suggestions.length && (
        <>
          <p className="answer-help-label">Pick one to use or edit it first:</p>
          <div className="answer-help-options">
            {check.suggestions.map((text) => (
              <button
                key={text}
                type="button"
                className="answer-help-option"
                disabled={disabled}
                onClick={() => onPick(text)}
              >
                {text}
              </button>
            ))}
          </div>
        </>
      )}
      {keepLabel && onKeep && (
        <button
          type="button"
          className="text-button"
          disabled={disabled}
          onClick={onKeep}
        >
          {keepLabel}
        </button>
      )}
      <p className="answer-help-note">{note}</p>
    </div>
  );
}
