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
    throw new Error(
      typeof detail === "string" ? detail : text || response.statusText,
    );
  }
  const type = response.headers.get("content-type") || "";
  if (type.includes("application/json")) {
    return response.json();
  }
  return response;
}

export const api = {
  logout: () => request("/api/logout", { method: "POST" }),
  members: () => request("/api/members"),
  login: (member_id, pin) =>
    request("/api/login", {
      method: "POST",
      body: JSON.stringify({ member_id, pin }),
    }),
  me: () => request("/api/me"),
  agents: () => request("/api/agents"),
  addAgent: (payload) =>
    request("/api/agents", { method: "POST", body: JSON.stringify(payload) }),
  updateAgent: (id, payload) =>
    request(`/api/agents/${encodeURIComponent(id)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  selectAgent: (agent_id) =>
    request("/api/agents/select", {
      method: "POST",
      body: JSON.stringify({ agent_id }),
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
  chat: (text, chatId, agentId, webSearch) =>
    request("/api/chat", {
      method: "POST",
      body: JSON.stringify({
        text,
        chat_id: chatId,
        agent_id: agentId || null,
        web_search: webSearch,
      }),
    }),
  upload: (file, chatId) => {
    const data = new FormData();
    data.append("file", file);
    if (chatId) data.append("chat_id", chatId);
    return request("/api/upload", { method: "POST", body: data });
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
