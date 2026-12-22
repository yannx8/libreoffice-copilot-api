const BASE_URL = import.meta.env.VITE_API_URL ?? 'http://127.0.0.1:8000/api/v1';
const SESSION_KEY = 'copilot.session';

export class ApiError extends Error {
  constructor(status, code, message) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

// sessionStorage: the session survives a reload and ends when the tab is closed.
export const loadSession = () => JSON.parse(sessionStorage.getItem(SESSION_KEY) ?? 'null');
export const saveSession = (session) => sessionStorage.setItem(SESSION_KEY, JSON.stringify(session));
export const clearSession = () => sessionStorage.removeItem(SESSION_KEY);

async function send(method, path, body) {
  const session = loadSession();
  const isForm = body instanceof FormData;
  const headers = {};
  if (session) headers.Authorization = `Bearer ${session.accessToken}`;
  if (body && !isForm) headers['Content-Type'] = 'application/json';
  let response;
  try {
    response = await fetch(BASE_URL + path, {method, headers, body: isForm || !body ? body : JSON.stringify(body)});
  } catch {
    throw new ApiError(0, 'API_UNREACHABLE', 'The server is not answering. Start the API, then try again.');
  }
  // Health answers 503 with a normal body when the database is down.
  if (!response.ok && path !== '/health') {
    const error = (await response.json().catch(() => null))?.error;
    if (response.status === 401 && session) {
      clearSession();
      window.dispatchEvent(new Event('session-expired'));
    }
    throw new ApiError(response.status, error?.code ?? 'UNKNOWN', error?.message ?? 'Something went wrong. Try again.');
  }
  return response;
}

const json = async (...args) => (await send(...args)).json();
export const get = (path) => json('GET', path);
export const post = (path, body) => json('POST', path, body);
export const put = (path, body) => json('PUT', path, body);

/** Files need the Authorization header, so a plain link cannot download them. */
export async function download(path) {
  const response = await send('GET', path);
  const disposition = response.headers.get('Content-Disposition') ?? '';
  const encoded = disposition.match(/filename\*=utf-8''([^;]+)/i)?.[1];
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a');
  link.href = url;
  link.download = encoded ? decodeURIComponent(encoded) : disposition.match(/filename="([^"]+)"/)?.[1] ?? 'document';
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
