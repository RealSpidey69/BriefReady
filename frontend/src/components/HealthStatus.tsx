import { apiFetch } from '../api';
import { useEffect, useState } from 'react';

export default function HealthStatus({
  onVoiceEnabled,
  onProcessing,
}: {
  onVoiceEnabled: (enabled: boolean) => void;
  onProcessing: (
    processing: { provider: string; evidenceFallback: boolean } | null,
  ) => void;
}) {
  const [health, setHealth] = useState('checking');
  const [attempt, setAttempt] = useState(0);
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    // A free hosted backend sleeps when idle and can take up to a minute to
    // wake, so wait longer and say what is happening after a few seconds.
    const timer = setTimeout(() => controller.abort(), 75000);
    const slowTimer = setTimeout(() => active && setSlow(true), 4000);
    async function check() {
      try {
        const response = await apiFetch('/health', {
          signal: controller.signal,
        });
        const data = await response.json();
        if (!response.ok || data?.status !== 'ok' || data?.database !== 'ok')
          throw new Error();
        if (active) {
          setHealth('healthy');
          const provider = response.headers?.get(
            'X-BriefReady-Analysis-Provider',
          );
          onProcessing(
            provider
              ? {
                  provider,
                  evidenceFallback:
                    response.headers?.get('X-BriefReady-Evidence-Fallback') ===
                    'enabled',
                }
              : null,
          );
          onVoiceEnabled(
            response.headers?.get('X-BriefReady-Voice') === 'enabled',
          );
        }
      } catch {
        if (active) setHealth('unavailable');
      } finally {
        clearTimeout(timer);
        clearTimeout(slowTimer);
        if (active) setSlow(false);
      }
    }
    void check();
    return () => {
      active = false;
      clearTimeout(timer);
      clearTimeout(slowTimer);
      controller.abort();
    };
  }, [attempt, onVoiceEnabled, onProcessing]);
  return (
    <div className="health">
      <p role="status">
        <span aria-hidden="true">{health === 'healthy' ? '●' : '○'} </span>
        {health === 'checking'
          ? slow
            ? 'Waking up the server. Free hosting can take up to a minute…'
            : 'Checking connection…'
          : health === 'healthy'
            ? 'Backend and database are healthy'
            : 'Unable to reach a healthy backend'}
      </p>
      <button
        disabled={health === 'checking'}
        onClick={() => {
          setHealth('checking');
          setAttempt(attempt + 1);
        }}
      >
        Check again
      </button>
    </div>
  );
}
