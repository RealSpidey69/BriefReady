import { useEffect, useRef, useState } from 'react';

type SpeechResult = { isFinal: boolean; 0: { transcript: string } };

type Recognition = {
  lang: string;
  continuous: boolean;
  onresult: ((event: { results: ArrayLike<SpeechResult> }) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
};

const languages = [
  ['en-US', 'English'],
  ['hi-IN', 'Hindi'],
  ['bn-IN', 'Bengali'],
  ['ta-IN', 'Tamil'],
  ['te-IN', 'Telugu'],
  ['mr-IN', 'Marathi'],
  ['ur-IN', 'Urdu'],
  ['es-ES', 'Spanish'],
  ['fr-FR', 'French'],
  ['ar-SA', 'Arabic'],
  ['zh-CN', 'Mandarin Chinese'],
  ['ja-JP', 'Japanese'],
] as const;

export default function BrowserVoiceCapture({
  disabled,
  onUse,
}: {
  disabled: boolean;
  onUse: (original: string) => void;
}) {
  const browser = window as typeof window & {
    SpeechRecognition?: new () => Recognition;
    webkitSpeechRecognition?: new () => Recognition;
  };
  const SpeechRecognition =
    browser.SpeechRecognition ?? browser.webkitSpeechRecognition;
  const active = useRef<Recognition | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const [consent, setConsent] = useState(false);
  const [listening, setListening] = useState(false);
  const [language, setLanguage] = useState('en-US');
  const [transcript, setTranscript] = useState('');
  const [verified, setVerified] = useState(false);
  const [message, setMessage] = useState('');

  useEffect(
    () => () => {
      window.clearTimeout(timer.current);
      const recognition = active.current;
      active.current = null;
      recognition?.abort();
    },
    [],
  );

  function start() {
    if (!SpeechRecognition || !consent || active.current || disabled) return;
    setTranscript('');
    setVerified(false);
    setMessage('');
    const recognition = new SpeechRecognition();
    active.current = recognition;
    recognition.lang = language;
    recognition.continuous = true;
    let heard = false;
    let failed = false;

    function finish() {
      if (active.current !== recognition) return;
      window.clearTimeout(timer.current);
      active.current = null;
      setListening(false);
    }

    recognition.onresult = ({ results }) => {
      if (active.current !== recognition) return;
      const words = Array.from(results)
        .filter((result) => result.isFinal)
        .map((result) => result[0].transcript)
        .join(' ')
        .slice(0, 20000);
      heard = !!words.trim();
      setTranscript(words);
    };
    recognition.onerror = ({ error }) => {
      if (active.current !== recognition) return;
      failed = true;
      setMessage(
        error === 'not-allowed'
          ? 'Microphone permission is required. You can still type or paste the request.'
          : 'Browser dictation could not finish. Try again or type the request.',
      );
      finish();
    };
    recognition.onend = () => {
      if (active.current !== recognition) return;
      finish();
      if (!heard && !failed)
        setMessage('No speech was recognised. Try again or type the request.');
    };
    try {
      recognition.start();
      setListening(true);
      timer.current = window.setTimeout(() => recognition.stop(), 60000);
    } catch {
      finish();
      setMessage(
        'Could not start browser dictation. You can still type or paste the request.',
      );
    }
  }

  return (
    <details className="capture-option browser-dictation">
      <summary>Dictate a request</summary>
      <div className="browser-dictation-body">
        {!SpeechRecognition ? (
          <p>
            Browser dictation is unavailable here. Try Chrome or Edge, or use
            your device’s keyboard dictation in the request field.
          </p>
        ) : (
          <>
            <label className="browser-dictation-field">
              Spoken language
              <select
                value={language}
                disabled={disabled || listening}
                onChange={(event) => setLanguage(event.target.value)}
              >
                {languages.map(([code, name]) => (
                  <option key={code} value={code}>
                    {name}
                  </option>
                ))}
              </select>
            </label>
            <label className="capture-check">
              <input
                type="checkbox"
                checked={consent}
                disabled={disabled || listening}
                onChange={(event) => setConsent(event.target.checked)}
              />
              <span>
                I agree to use browser dictation. My browser may send audio to
                its speech recognition service.
              </span>
            </label>
            <div className="browser-dictation-actions">
              <button
                type="button"
                className="button small"
                disabled={!listening && (disabled || !consent)}
                onClick={() => (listening ? active.current?.stop() : start())}
              >
                {listening ? 'Stop recording' : 'Start recording'}
              </button>
              <p role="status">{listening ? 'Listening…' : message}</p>
            </div>
            {transcript && !listening && (
              <>
                <label htmlFor="browser-transcript">Original transcript</label>
                <textarea
                  id="browser-transcript"
                  dir="auto"
                  value={transcript}
                  readOnly
                  rows={3}
                />
                <label className="capture-check">
                  <input
                    type="checkbox"
                    checked={verified}
                    disabled={disabled}
                    onChange={(event) => setVerified(event.target.checked)}
                  />
                  <span>I reviewed the transcript.</span>
                </label>
                <button
                  type="button"
                  className="button ghost small"
                  disabled={disabled || !verified}
                  onClick={() => {
                    onUse(transcript);
                    setMessage(
                      'Transcript added to the request. You can edit it before analysing.',
                    );
                  }}
                >
                  Use reviewed transcript
                </button>
              </>
            )}
          </>
        )}
      </div>
    </details>
  );
}
