async function request(path, options = {}) {
  const response = await fetch(path, {
    credentials: "include",
    ...options,
    headers: {
      ...(options.body instanceof FormData
        ? {}
        : { "Content-Type": "application/json" }),
      ...(options.headers || {}),
    },
  });
  if (!response.ok) {
    const text = await response.text();
    let detail;
    try {
      detail = JSON.parse(text).detail;
    } catch {
      /* Plain-text error */
    }
    const error = new Error(
      typeof detail === "string" ? detail : text || response.statusText,
    );
    error.status = response.status;
    throw error;
  }
  const type = response.headers.get("content-type") || "";
  if (type.includes("application/json")) {
    return response.json();
  }
  return response;
}

const write = (path, method, body) =>
  request(path, { method, body: JSON.stringify(body) });
export const api = {
  editProfile: (body) => write("/api/me", "PATCH", body),
  accounts: () => request("/api/admin/users"),
  saveAccount: (id, body) =>
    id
      ? write("/api/admin/users/" + encodeURIComponent(id), "PATCH", body)
      : write("/api/admin/users", "POST", body),
  setAccess: ({ id, active, revision }) =>
    write("/api/admin/users/" + encodeURIComponent(id) + "/access", "PATCH", {
      active: !active,
      revision,
    }),
  deleteAccount: ({ id, revision }) =>
    write(
      "/api/admin/users/" + encodeURIComponent(id) + "?revision=" + revision,
      "DELETE",
    ),
  avatar: (file) => {
    const data = new FormData();
    data.append("file", file);
    return request("/api/me/avatar", { method: "POST", body: data });
  },
  notifications: () => request("/api/notifications"),
  markRead: (id) => write(`/api/notifications/${id}/read`, "POST", {}),
  lists: () => request("/api/lists"),
  list: (id) => request(`/api/lists/${id}`),
  createList: (title, scope) => write("/api/lists", "POST", { title, scope }),
  renameList: ({ id, version }, title) =>
    write(`/api/lists/${id}`, "PATCH", { version, title }),
  deleteList: ({ id, version }) =>
    write(`/api/lists/${id}?version=${version}`, "DELETE"),
  addListItem: ({ id, version }, text) =>
    write(`/api/lists/${id}/items`, "POST", { version, text }),
  patchListItem: ({ id, version }, item, fields) =>
    write(`/api/lists/${id}/items/${item}`, "PATCH", { version, ...fields }),
  deleteListItem: ({ id, version }, item) =>
    write(`/api/lists/${id}/items/${item}?version=${version}`, "DELETE"),
  logout: () => request("/api/logout", { method: "POST" }),
  members: () => request("/api/members"),
  login: (member_id, pin) =>
    request("/api/login", {
      method: "POST",
      body: JSON.stringify({ member_id, pin }),
    }),
  me: () => request("/api/me"),
  extensions: () => request("/api/extensions"),
  addExtension: (kind, body) => write("/api/extensions/" + kind, "POST", body),
  removeExtension: (kind, id) =>
    write("/api/extensions/" + kind + "/" + encodeURIComponent(id), "DELETE"),
  previewAgent: (id, source) =>
    write(`/api/agents/${encodeURIComponent(id)}/preview`, "POST", { source }),
  agents: () => request("/api/agents"),
  addAgent: (payload) =>
    request("/api/agents", { method: "POST", body: JSON.stringify(payload) }),
  updateAgent: (id, payload) =>
    request(`/api/agents/${encodeURIComponent(id)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  selectAgent: (agent_id, chat_id) =>
    request("/api/agents/select", {
      method: "POST",
      body: JSON.stringify({ agent_id, chat_id }),
    }),
  chats: (agentId) =>
    request(
      agentId
        ? `/api/chats?agent_id=${encodeURIComponent(agentId)}`
        : "/api/chats",
    ),
  createChat: (agentId) =>
    request("/api/chats", {
      method: "POST",
      body: JSON.stringify({ agent_id: agentId || null }),
    }),
  patchChat: (chatId, payload) =>
    request(`/api/chats/${chatId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  chatHistory: (chatId) => request(`/api/chats/${chatId}`),
  history: (chatId) =>
    request(
      chatId
        ? `/api/history?chat_id=${encodeURIComponent(chatId)}`
        : "/api/history",
    ),
  runs: (chat) => request(`/api/chats/${chat}/runs`),
  control: (chat, id, prompt) =>
    write(`/api/chats/${chat}/runs/${id}`, "POST", { prompt }),
  chat: (text, chatId, agentId, webSearch, session_id) =>
    request("/api/chat", {
      method: "POST",
      body: JSON.stringify({
        text,
        chat_id: chatId,
        agent_id: agentId || null,
        web_search: webSearch,
        session_id,
      }),
    }),
  upload: (file, chatId) => {
    const data = new FormData();
    data.append("file", file);
    if (chatId) data.append("chat_id", chatId);
    return request("/api/upload", {
      method: "POST",
      body: data,
      headers: { "Idempotency-Key": crypto.randomUUID() },
    });
  },
  hitl: () => request("/api/hitl"),
  resolveHitl: (id, approved) =>
    request(`/api/hitl/${id}`, {
      method: "POST",
      body: JSON.stringify({ approved }),
    }),
  calendarRequests: () => request("/api/calendar-requests"),
  decideCalendar: (requester, approved) =>
    request(`/api/calendar-requests/${requester}`, {
      method: "POST",
      body: JSON.stringify({ approved }),
    }),
  calendar: (month, owner) => {
    const params = new URLSearchParams();
    if (month) params.set("month", month);
    if (owner) params.set("owner", owner);
    const query = params.toString();
    return request(query ? `/api/calendar?${query}` : "/api/calendar");
  },
  addEvent: (payload) =>
    request("/api/calendar", { method: "POST", body: JSON.stringify(payload) }),
  deleteEvent: (id) => request(`/api/calendar/${id}`, { method: "DELETE" }),
  calendarAccess: () => request("/api/calendar-access"),
  requestCalendar: (ownerId) =>
    request(`/api/calendar-access/${ownerId}`, {
      method: "POST",
      body: JSON.stringify({}),
    }),
  revokeCalendar: (viewerId) =>
    request(`/api/calendar-access/${viewerId}/revoke`, {
      method: "POST",
      body: JSON.stringify({}),
    }),
  tasks: (mine = false) =>
    request(`/api/tasks?mine=${mine ? "true" : "false"}`),
  suggestSubtasks: (payload, signal) =>
    request("/api/tasks/suggest-subtasks", {
      method: "POST",
      body: JSON.stringify(payload),
      signal,
    }),
  addTask: (payload) =>
    request("/api/tasks", { method: "POST", body: JSON.stringify(payload) }),
  patchTask: (id, payload) =>
    request(`/api/tasks/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  epics: () => request("/api/epics"),
  addEpic: (payload) =>
    request("/api/epics", { method: "POST", body: JSON.stringify(payload) }),
  patchEpic: (id, payload) =>
    request(`/api/epics/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
};
