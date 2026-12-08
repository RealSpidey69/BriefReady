const key = 'briefready.activeSession';

export function savedSession(): string | null {
  try {
    const id = sessionStorage.getItem(key);
    return id && /^[a-f0-9-]{36}$/i.test(id) ? id : null;
  } catch {
    return null;
  }
}

export function saveSession(id: string | null) {
  try {
    if (id) sessionStorage.setItem(key, id);
    else sessionStorage.removeItem(key);
  } catch {
    // The active workspace still works when tab storage is unavailable.
  }
}
