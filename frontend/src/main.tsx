import React from 'react';
import ReactDOM from 'react-dom/client';
import App from './App';
import ClientAnswerPage from './components/ClientAnswerPage';
import './styles.css';

// A private client link (?answer=TOKEN) opens only the answer page.
const answerToken = new URLSearchParams(window.location.search).get('answer');

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    {answerToken ? <ClientAnswerPage token={answerToken} /> : <App />}
  </React.StrictMode>,
);
