// All communication with the FastAPI backend lives in this file.
const API_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";
const TOKEN_KEY = "docqa_token";

export const session = {
  get token() {
    return localStorage.getItem(TOKEN_KEY);
  },
  save(token) {
    localStorage.setItem(TOKEN_KEY, token);
  },
  clear() {
    localStorage.removeItem(TOKEN_KEY);
  },
};

function errorMessage(data, fallback) {
  const detail = data && data.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length) return detail.map((d) => d.msg).join(". ");
  return fallback;
}

async function request(path, { method = "GET", json, form } = {}) {
  const headers = {};
  if (session.token) headers.Authorization = `Bearer ${session.token}`;
  let body;
  if (json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(json);
  } else if (form) {
    body = form; // the browser sets the multipart boundary itself
  }

  let res;
  try {
    res = await fetch(`${API_URL}${path}`, { method, headers, body });
  } catch {
    throw new Error(`Cannot reach the server at ${API_URL}. Is the backend running?`);
  }

  if (res.status === 401 && session.token && !path.startsWith("/auth/")) {
    session.clear();
    window.dispatchEvent(new Event("docqa:signed-out"));
  }
  if (!res.ok) {
    let data = null;
    try {
      data = await res.json();
    } catch {
      /* the body was not JSON */
    }
    throw new Error(errorMessage(data, `Request failed (${res.status})`));
  }
  return res.status === 204 ? null : res.json();
}

export const api = {
  register: (email, password) => request("/auth/register", { method: "POST", json: { email, password } }),
  login: (email, password) => request("/auth/login", { method: "POST", json: { email, password } }),
  me: () => request("/auth/me"),

  documents: () => request("/documents"),
  upload: (file) => {
    const form = new FormData();
    form.append("file", file);
    return request("/documents", { method: "POST", form });
  },
  deleteDocument: (id) => request(`/documents/${id}`, { method: "DELETE" }),

  conversations: () => request("/chat/conversations"),
  messages: (id) => request(`/chat/conversations/${id}/messages`),
  deleteConversation: (id) => request(`/chat/conversations/${id}`, { method: "DELETE" }),
};

// --- Streaming chat --------------------------------------------------------------
// The browser's EventSource cannot send a POST body or an Authorization header, so we read
// the Server-Sent Events by hand from a normal fetch() response stream.

function parseEvent(raw) {
  let name = "message";
  const dataLines = [];
  for (const line of raw.split("\n")) {
    if (line.startsWith("event:")) name = line.slice(6).trim();
    else if (line.startsWith("data:")) dataLines.push(line.slice(5).trim());
  }
  if (!dataLines.length) return null;
  try {
    return { name, data: JSON.parse(dataLines.join("\n")) };
  } catch {
    return null;
  }
}

export async function streamChat({ question, conversationId, documentIds, signal, onEvent }) {
  let res;
  try {
    res = await fetch(`${API_URL}/chat/stream`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${session.token}` },
      body: JSON.stringify({
        question,
        conversation_id: conversationId ?? null,
        document_ids: documentIds && documentIds.length ? documentIds : null,
      }),
      signal,
    });
  } catch (err) {
    if (err.name === "AbortError") throw err;
    throw new Error(`Cannot reach the server at ${API_URL}. Is the backend running?`);
  }
  if (res.status === 401) {
    session.clear();
    window.dispatchEvent(new Event("docqa:signed-out"));
  }
  if (!res.ok || !res.body) {
    let data = null;
    try {
      data = await res.json();
    } catch {
      /* ignore */
    }
    throw new Error(errorMessage(data, `Request failed (${res.status})`));
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let end;
    while ((end = buffer.indexOf("\n\n")) !== -1) {
      const event = parseEvent(buffer.slice(0, end));
      buffer = buffer.slice(end + 2);
      if (event) onEvent(event.name, event.data);
    }
  }
}
