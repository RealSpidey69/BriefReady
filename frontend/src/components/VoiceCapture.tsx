import { apiFetch } from '../api';
import { useEffect, useRef, useState } from 'react';

const formats = [
  'audio/webm;codecs=opus',
  'audio/ogg;codecs=opus',
  'audio/mp4',
];

export default function VoiceCapture({
  disabled,
  onUse,
}: {
  disabled: boolean;
  onUse: (original: string) => void;
}) {
  const [consent, setConsent] = useState(false);
  const [phase, setPhase] = useState<
    'idle' | 'starting' | 'recording' | 'uploading'
  >('idle');
  const [transcript, setTranscript] = useState('');
  const [verified, setVerified] = useState(false);
  const [message, setMessage] = useState('');
  const recorder = useRef<MediaRecorder | null>(null);
  const stream = useRef<MediaStream | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const active = useRef(false);
  const upload = useRef<AbortController | null>(null);
  const supported =
    typeof MediaRecorder !== 'undefined' &&
    !!navigator.mediaDevices?.getUserMedia;

  useEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
      upload.current?.abort();
      if (timer.current) clearTimeout(timer.current);
      if (recorder.current?.state === 'recording') recorder.current.stop();
      stream.current?.getTracks().forEach((track) => track.stop());
    };
  }, []);

  async function start() {
    if (!consent || !supported || disabled) return;
    setPhase('starting');
    setMessage('');
    setTranscript('');
    setVerified(false);
    try {
      const microphone = await navigator.mediaDevices.getUserMedia({
        audio: true,
      });
      if (!active.current) {
        microphone.getTracks().forEach((track) => track.stop());
        return;
      }
      stream.current = microphone;
      const format = formats.find((type) =>
        MediaRecorder.isTypeSupported(type),
      );
      const recording = new MediaRecorder(
        microphone,
        format ? { mimeType: format } : undefined,
      );
      recorder.current = recording;
      const chunks: Blob[] = [];
      recording.ondataavailable = ({ data }) => {
        if (data.size) chunks.push(data);
      };
      recording.onerror = () => {
        if (!active.current) return;
        chunks.length = 0;
        setMessage('Recording failed. You can type or paste your request.');
      };
      recording.onstop = async () => {
        microphone.getTracks().forEach((track) => track.stop());
        if (timer.current) clearTimeout(timer.current);
        if (!active.current) return;
        if (!chunks.length) {
          setPhase('idle');
          return;
        }
        setPhase('uploading');
        const controller = new AbortController();
        upload.current = controller;
        try {
          const blob = new Blob(chunks, {
            type: recording.mimeType || chunks[0].type,
          });
          const response = await apiFetch('/transcribe', {
            method: 'POST',
            headers: {
              'Content-Type': blob.type,
              'X-BriefReady-Voice-Consent': 'accepted',
            },
            body: blob,
            signal: AbortSignal.any([
              controller.signal,
              AbortSignal.timeout(120000),
            ]),
          });
          if (!response.ok) throw new Error();
          const data: { transcript: string } = await response.json();
          if (active.current) setTranscript(data.transcript);
        } catch {
          if (active.current)
            setMessage(
              'Audio could not be transcribed. You can type or paste your request.',
            );
        } finally {
          if (active.current) setPhase('idle');
        }
      };
      recording.start();
      timer.current = setTimeout(() => {
        if (recording.state === 'recording') recording.stop();
      }, 60000);
      setPhase('recording');
    } catch {
      stream.current?.getTracks().forEach((track) => track.stop());
      if (active.current) {
        setPhase('idle');
        setMessage(
          'Microphone access is unavailable. You can type or paste your request.',
        );
      }
    }
  }

  return (
    <details className="capture-option">
      <summary>Dictate a request</summary>
      {supported ? (
        <>
          <label className="capture-check">
            <input
              type="checkbox"
              checked={consent}
              disabled={disabled || phase !== 'idle'}
              onChange={(event) => setConsent(event.target.checked)}
            />
            I agree to record up to 60 seconds and send the audio to BriefReady
            for transcription. The audio is discarded after processing.
          </label>
          <div className="capture-actions">
            {phase === 'recording' ? (
              <button
                type="button"
                className="button ghost small"
                onClick={() => recorder.current?.stop()}
              >
                Stop recording
              </button>
            ) : (
              <button
                type="button"
                className="button ghost small"
                disabled={disabled || !consent || phase !== 'idle'}
                onClick={() => void start()}
              >
                Start recording
              </button>
            )}
          </div>
          <p role="status">
            {phase === 'starting' && 'Waiting for microphone access…'}
            {phase === 'recording' && 'Recording…'}
            {phase === 'uploading' && 'Transcribing…'}
            {message}
          </p>
          {transcript && (
            <>
              <label htmlFor="voice-transcript">Original transcript</label>
              <textarea
                id="voice-transcript"
                value={transcript}
                rows={3}
                readOnly
              />
              <label className="capture-check">
                <input
                  type="checkbox"
                  checked={verified}
                  disabled={disabled}
                  onChange={(event) => setVerified(event.target.checked)}
                />
                I reviewed the transcript. I’ll correct any errors in the
                request before analysing it.
              </label>
              <button
                type="button"
                className="button ghost small"
                disabled={disabled || !verified}
                onClick={() => {
                  onUse(transcript);
                  setMessage('Transcript added to the editable request.');
                }}
              >
                Use reviewed transcript
              </button>
            </>
          )}
        </>
      ) : (
        <p>
          Recording is unavailable in this browser. You can type or paste your
          request.
        </p>
      )}
    </details>
  );
}
