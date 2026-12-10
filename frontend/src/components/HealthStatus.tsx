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
  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    const timer = setTimeout(() => controller.abort(), 5000);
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
      }
    }
    void check();
    return () => {
      active = false;
      clearTimeout(timer);
      controller.abort();
    };
  }, [attempt, onVoiceEnabled, onProcessing]);
  return (
    <div className="health">
      <p role="status">
        <span aria-hidden="true">{health === 'healthy' ? '●' : '○'} </span>
        {health === 'checking'
          ? 'Checking connection…'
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
