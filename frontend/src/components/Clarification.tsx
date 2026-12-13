import { apiFetch } from '../api';
import { useState } from 'react';

export type Question = {
  id: string;
  text: string;
  status: 'open' | 'deferred';
};

export type AnswerAction = 'accept' | 'edit' | 'reject' | 'defer';

export type Answered = {
  id: string;
  text: string;
  label: string;
  answer: string;
  quotation: string | null;
};

export type Submission = {
  question_id: string;
  source_id: string;
  text: string;
  submitted_at: string;
};

export type Answerer = 'self' | 'client';

export type Draft = {
  status: string;
  fields: { label: string; value: string }[];
};

function QuestionCard({
  question,
  busy,
  respond,
  editQuestion,
  answerer,
  submission,
  dismissSubmission,
}: {
  question: Question;
  busy: boolean;
  editQuestion?: (question: Question, text: string) => Promise<boolean>;
  respond: (id: string, action: AnswerAction, text: string) => Promise<boolean>;
  answerer?: Answerer | null;
  submission?: Submission;
  dismissSubmission?: (submission: Submission) => Promise<boolean>;
}) {
  const [text, setText] = useState('');
  const [wording, setWording] = useState<string | null>(null);

  async function submit(action: AnswerAction) {
    if (await respond(question.id, action, text)) setText('');
  }

  return (
    <li className="result-item question-card">
      <h4>{question.text}</h4>
      {editQuestion &&
        (wording === null ? (
          <button
            type="button"
            className="text-button"
            disabled={busy}
            onClick={() => setWording(question.text)}
          >
            Edit question
          </button>
        ) : (
          <div>
            <label htmlFor={`question-wording-${question.id}`}>
              Question wording
            </label>
            <input
              id={`question-wording-${question.id}`}
              type="text"
              dir="auto"
              maxLength={500}
              value={wording}
              disabled={busy}
              onChange={(event) => setWording(event.target.value)}
            />
            <div className="clarification-actions">
              <button
                type="button"
                className="button ghost small"
                disabled={busy || !wording.trim()}
                onClick={async () => {
                  if (await editQuestion(question, wording)) setWording(null);
                }}
              >
                Save question
              </button>
              <button
                type="button"
                className="text-button"
                disabled={busy}
                onClick={() => setWording(null)}
              >
                Cancel question edit
              </button>
            </div>
          </div>
        ))}
      {question.status === 'deferred' && (
        <p className="result-note">Deferred</p>
      )}
      {submission && (
        <div
          className="client-submission"
          role="group"
          aria-label="Answer from your client"
        >
          <p>
            <strong>Your client answered:</strong>{' '}
            <span dir="auto">“{submission.text}”</span>
          </p>
          <div className="clarification-actions">
            <button
              type="button"
              className="button small"
              disabled={busy}
              onClick={() =>
                void respond(question.id, 'accept', submission.text)
              }
            >
              Use this answer
            </button>
            {dismissSubmission && (
              <button
                type="button"
                className="text-button"
                disabled={busy}
                onClick={() => void dismissSubmission(submission)}
              >
                Ignore
              </button>
            )}
          </div>
        </div>
      )}
      <label htmlFor={`answer-${question.id}`}>
        {answerer === 'self' ? 'Your answer' : 'Client’s answer'}
      </label>
      <textarea
        dir="auto"
        id={`answer-${question.id}`}
        value={text}
        onChange={(event) => setText(event.target.value)}
        disabled={busy}
        maxLength={2000}
        rows={3}
      />
      <div className="clarification-actions">
        <button
          className="button small"
          disabled={busy || !text.trim()}
          onClick={() => void submit('accept')}
        >
          Accept answer
        </button>
        <button
          className="button ghost small"
          disabled={busy || !text.trim()}
          onClick={() => void submit('edit')}
        >
          Save corrected answer
        </button>
        <button
          className="text-button"
          disabled={busy}
          onClick={() => void submit('reject')}
        >
          Reject
        </button>
        <button
          className="text-button"
          disabled={busy || question.status === 'deferred'}
          onClick={() => void submit('defer')}
        >
          Defer
        </button>
      </div>
    </li>
  );
}

function AnsweredCard({
  question,
  busy,
  respond,
}: {
  question: Answered;
  busy: boolean;
  respond: (id: string, action: AnswerAction, text: string) => Promise<boolean>;
}) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(question.answer);

  return (
    <li className="result-item question-card answered-card">
      <h4>{question.text}</h4>
      <p>
        <strong>{question.label}:</strong>{' '}
        {question.quotation ? `“${question.quotation}”` : question.answer}
      </p>
      {editing ? (
        <>
          <label htmlFor={`correct-${question.id}`}>Corrected answer</label>
          <textarea
            dir="auto"
            id={`correct-${question.id}`}
            value={text}
            onChange={(event) => setText(event.target.value)}
            disabled={busy}
            maxLength={2000}
            rows={3}
          />
          <div className="clarification-actions">
            <button
              className="button small"
              disabled={busy || !text.trim() || text === question.answer}
              onClick={async () => {
                if (await respond(question.id, 'edit', text)) setEditing(false);
              }}
            >
              Save correction
            </button>
            <button
              className="text-button"
              disabled={busy}
              onClick={() => {
                setText(question.answer);
                setEditing(false);
              }}
            >
              Cancel
            </button>
          </div>
        </>
      ) : (
        <button
          className="text-button"
          disabled={busy}
          onClick={() => setEditing(true)}
        >
          Correct answer
        </button>
      )}
    </li>
  );
}

export default function Clarification({
  sessionId,
  questions,
  answered = [],
  notice = '',
  draft,
  busy,
  generate,
  preview,
  respond,
  editQuestion,
  answerer = null,
  submissions = [],
  dismissSubmission,
}: {
  sessionId: string;
  questions: Question[] | null;
  answerer?: Answerer | null;
  submissions?: Submission[];
  dismissSubmission?: (submission: Submission) => Promise<boolean>;
  answered?: Answered[];
  notice?: string;
  draft: Draft | null;
  busy: boolean;
  editQuestion?: (question: Question, text: string) => Promise<boolean>;
  generate: () => Promise<void>;
  preview: () => Promise<void>;
  respond: (id: string, action: AnswerAction, text: string) => Promise<boolean>;
}) {
  const [copyStatus, setCopyStatus] = useState('');
  const [copyText, setCopyText] = useState('');

  async function copyQuestions() {
    setCopyStatus('');
    setCopyText('');
    try {
      const response = await apiFetch(
        `/sessions/${sessionId}/questions/export`,
      );
      if (!response.ok) throw new Error();
      const text = await response.text();
      try {
        await navigator.clipboard.writeText(text);
        setCopyStatus('Questions copied.');
      } catch {
        setCopyText(text);
      }
    } catch {
      setCopyStatus('Questions could not be copied. Try again.');
    }
  }

  return (
    <section
      className="clarification-panel"
      aria-labelledby="clarification-title"
      aria-busy={busy}
    >
      <h3 id="clarification-title">
        {answerer === 'self'
          ? 'Answer these questions'
          : 'Ask the client first'}
      </h3>
      <div className="clarification-actions">
        <button
          className="button ghost small"
          disabled={busy}
          onClick={() => void generate()}
        >
          {questions ? 'Refresh questions' : 'Generate questions'}
        </button>
        <button
          className="button ghost small"
          disabled={busy}
          onClick={() => void preview()}
        >
          Preview draft
        </button>
        {!!questions?.length && (
          <button
            className="button ghost small"
            disabled={busy}
            onClick={() => void copyQuestions()}
          >
            Copy questions
          </button>
        )}
      </div>
      {copyStatus && <p role="status">{copyStatus}</p>}
      {copyText && (
        <textarea
          dir="auto"
          aria-label="Questions to copy"
          readOnly
          value={copyText}
          rows={6}
        />
      )}
      {!!questions?.length && (
        <>
          <p className="result-note">
            {answerer === 'self'
              ? 'Type your own answer. Accept answer makes it part of the brief.'
              : 'Enter the client’s words. Use Save corrected answer if you’ve corrected the text with the client.'}
          </p>
          <ol className="question-list">
            {questions.map((question) => (
              <QuestionCard
                key={question.id}
                question={question}
                busy={busy}
                respond={respond}
                editQuestion={editQuestion}
                answerer={answerer}
                submission={submissions.find(
                  (item) => item.question_id === question.id,
                )}
                dismissSubmission={dismissSubmission}
              />
            ))}
          </ol>
        </>
      )}
      {questions?.length === 0 && (
        <p className="result-note">No open or deferred questions.</p>
      )}
      {notice && <p role="status">{notice}</p>}
      {!!answered.length && (
        <section aria-label="Answered questions">
          <h4>Answered</h4>
          <p className="result-note">
            If the client changes an answer, correct it here. The earlier answer
            stays in the history, and the brief needs approving again.
          </p>
          <ol className="question-list">
            {answered.map((question) => (
              <AnsweredCard
                key={`${question.id}:${question.answer}`}
                question={question}
                busy={busy}
                respond={respond}
              />
            ))}
          </ol>
        </section>
      )}
      {draft && (
        <section className="draft-preview" aria-label="Draft preview">
          <h4>{draft.status}</h4>
          <dl>
            {draft.fields.map(({ label, value }, index) => (
              <div key={index}>
                <dt>{label}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
        </section>
      )}
    </section>
  );
}
