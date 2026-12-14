import { useEffect, useState } from 'react';
import App from './App';
import ClientAnswerPage from './components/ClientAnswerPage';
import Studio from './components/Studio';

/** Chooses the page: a client's answer link, the workspace, or the landing page. */
export default function Root() {
  const [hash, setHash] = useState(window.location.hash);
  useEffect(() => {
    const update = () => setHash(window.location.hash);
    window.addEventListener('hashchange', update);
    return () => window.removeEventListener('hashchange', update);
  }, []);

  const answerToken = new URLSearchParams(window.location.search).get('answer');
  if (answerToken) return <ClientAnswerPage token={answerToken} />;
  if (hash.startsWith('#app'))
    return <Studio key={hash} startWithExample={hash === '#app/example'} />;
  return <App />;
}
