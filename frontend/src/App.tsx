import { useEffect, useState } from 'react';

type Health = 'checking' | 'healthy' | 'unavailable';

export default function App() {
  const [health, setHealth] = useState<Health>('checking');
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    const timeout = setTimeout(() => controller.abort(), 5000);
    async function check() {
      try {
        const response = await fetch('/health', { signal: controller.signal });
        if (!response.ok) throw new Error('Health request failed');
        const data: unknown = await response.json();
        if (
          !data ||
          typeof data !== 'object' ||
          !('status' in data) ||
          data.status !== 'ok' ||
          !('database' in data) ||
          data.database !== 'ok'
        )
          throw new Error('Invalid health response');
        if (active) setHealth('healthy');
      } catch {
        if (active) setHealth('unavailable');
      } finally {
        clearTimeout(timeout);
      }
    }
    void check();
    return () => {
      active = false;
      clearTimeout(timeout);
      controller.abort();
    };
  }, [attempt]);

  const messages = {
    checking: 'Checking connection…',
    healthy: 'Backend and database are healthy',
    unavailable: 'Unable to reach a healthy backend',
  };

  return (
    <div className="min-h-screen bg-[#f5f7f6] text-slate-900">
      <header className="border-b border-slate-200 bg-white px-6 py-5 sm:px-12">
        <div className="mx-auto flex max-w-5xl items-center justify-between gap-4">
          <span className="text-lg font-semibold">
            BriefReady<span className="text-emerald-700">.</span>
          </span>
          <span className="text-xs font-medium uppercase tracking-widest text-slate-500">
            Phase 00 / Foundation
          </span>
        </div>
      </header>
      <main className="mx-auto max-w-5xl px-6 py-20 sm:px-12 sm:py-28">
        <p className="mb-5 text-xs font-semibold uppercase tracking-widest text-emerald-800">
          Development workspace
        </p>
        <h1 className="text-4xl font-semibold leading-tight sm:text-5xl">
          A foundation for clarity.
        </h1>
        <p className="mt-6 max-w-lg text-lg leading-8 text-slate-600">
          The BriefReady foundation is running. This placeholder checks the
          connection between the frontend, API, and database.
        </p>
        <section
          aria-labelledby="connection-title"
          className="mt-12 max-w-xl rounded-lg border border-slate-200 bg-white p-6"
        >
          <h2 id="connection-title" className="text-sm font-semibold">
            System connection
          </h2>
          <p
            role="status"
            className="mt-4 flex items-start gap-3 text-sm text-slate-700"
          >
            <span
              aria-hidden="true"
              className={`mt-1 h-2.5 w-2.5 shrink-0 rounded-full ${health === 'healthy' ? 'bg-emerald-600' : health === 'unavailable' ? 'bg-red-600' : 'bg-amber-500'}`}
            />
            {messages[health]}
          </p>
          {health === 'unavailable' && (
            <p className="mt-3 text-sm text-slate-600">
              Check that the API is running, then try again.
            </p>
          )}
          <button
            disabled={health === 'checking'}
            onClick={() => {
              setHealth('checking');
              setAttempt((value) => value + 1);
            }}
            className="mt-6 rounded-md border border-slate-300 px-4 py-2 text-sm font-medium hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-emerald-700 disabled:opacity-50"
          >
            Check again
          </button>
        </section>
        <p className="mt-8 text-sm text-slate-500">
          Foundation only. Project workflows will arrive in later phases.
        </p>
      </main>
    </div>
  );
}
