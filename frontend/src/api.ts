export function apiFetch(
  path: string,
  options?: RequestInit,
): Promise<Response> {
  const base = import.meta.env.VITE_API_BASE_URL?.replace(/\/+$/, '') ?? '';
  return fetch(`${base}${path}`, {
    ...options,
    credentials: 'omit',
    referrerPolicy: 'no-referrer',
  });
}
