import type { Answerer } from './Clarification';

const key = (sessionId: string) => `briefready.answerer.${sessionId}`;

export function savedAnswerer(sessionId: string): Answerer | null {
  try {
    const value = sessionStorage.getItem(key(sessionId));
    return value === 'self' || value === 'client' ? value : null;
  } catch {
    return null;
  }
}

export function saveAnswerer(sessionId: string, value: Answerer) {
  try {
    sessionStorage.setItem(key(sessionId), value);
  } catch {
    // Tab storage can be unavailable; the choice then lasts until reload.
  }
}

export function answerLink(token: string) {
  const url = new URL(window.location.href);
  url.hash = '';
  url.search = `?answer=${encodeURIComponent(token)}`;
  return url.toString();
}

export function shareMessage(link: string) {
  return `Hi! Could you answer a few quick questions about your project? It takes a couple of minutes: ${link}`;
}
