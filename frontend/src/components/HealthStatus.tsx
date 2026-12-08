import { useEffect, useState } from 'react';

export default function HealthStatus({
  onVoiceEnabled,
}: {
  onVoiceEnabled: (enabled: boolean) => void;
}) {
  const [health, setHealth] = useState('checking');
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    const timer = setTimeout(() => controller.abort(), 5000);
    async function check() {
      try {
        const response = await fetch('/health', { signal: controller.signal });
        const data = await response.json();
        if (!response.ok || data?.status !== 'ok' || data?.database !== 'ok')
          throw new Error();
        if (active) {
          setHealth('healthy');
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
  }, [attempt, onVoiceEnabled]);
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
