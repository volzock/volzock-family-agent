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

async function streamChat(body, onDelta, onStart) {
  const response = await request("/api/chat/stream", {
    method: "POST",
    body: JSON.stringify(body),
  });
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done)
        throw new Error("Поток ответа прерван. Проверьте историю чата.");
      const lines = (buffer + value).split("\n");
      buffer = lines.pop();
      for (const line of lines) {
        if (!line.trim()) continue;
        const event = JSON.parse(line);
        if (event.type === "run") onStart(event.id);
        if (event.type === "delta") onDelta(event.text);
        if (event.type === "reset") onDelta("");
        if (event.type === "error") throw new Error(event.detail);
        if (event.type === "done") return event;
      }
    }
  } finally {
    await reader.cancel().catch(() => {});
  }
}

const write = (path, method, body) =>
  request(path, { method, body: JSON.stringify(body) });
const workspace = "/api/workspace";
const fileUrl = ({ path, revision }) =>
  workspace + "/content?" + new URLSearchParams({ path, revision });
export const api = {
  files: (since, signal) =>
    request(workspace + "?" + new URLSearchParams({ since }), { signal }),
  fileUrl,
  fileContent: (item, signal) =>
    request(fileUrl(item), { signal }).then((response) =>
      response.arrayBuffer(),
    ),
  changeFile: (body) => write(workspace, "POST", body),
  uploadFile: (folder, file) => {
    const body = new FormData();
    body.append("file", file);
    return request(workspace + "/upload?" + new URLSearchParams({ folder }), {
      method: "POST",
      body,
    });
  },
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
  configFiles: (revision) =>
    request("/api/config-files?revision=" + encodeURIComponent(revision)),
  readConfig: (key) =>
    request("/api/config-files/source?key=" + encodeURIComponent(key)),
  saveConfig: (key, body) =>
    write(
      "/api/config-files/source?key=" + encodeURIComponent(key),
      "PATCH",
      body,
    ),
  extensions: () => request("/api/extensions"),
  addExtension: (kind, body) => write("/api/extensions/" + kind, "POST", body),
  removeExtension: (kind, id) =>
    write("/api/extensions/" + kind + "/" + encodeURIComponent(id), "DELETE"),
  previewAgent: (id, source) =>
    write(`/api/agents/${encodeURIComponent(id)}/preview`, "POST", { source }),
  providers: () => request("/api/providers"),
  saveProvider: (body) => write("/api/providers", "POST", body),
  discoverModels: (body) => write("/api/providers/models", "POST", body),
  deleteProvider: (id) =>
    request("/api/providers/" + encodeURIComponent(id), { method: "DELETE" }),
  defaultModel: (value) => write("/api/providers", "PATCH", { default: value }),
  agentAvailability: (id, web) =>
    request(`/api/agents/${encodeURIComponent(id)}/availability?web_enabled=${web}`),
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
  chatFolders: () => request("/api/chat-folders"),
  saveChatFolder: (id, name) =>
    write(
      id ? "/api/chat-folders/" + encodeURIComponent(id) : "/api/chat-folders",
      id ? "PATCH" : "POST",
      { name },
    ),
  deleteChatFolder: (id) =>
    request("/api/chat-folders/" + encodeURIComponent(id), {
      method: "DELETE",
    }),
  deleteChats: (ids) => write("/api/chats/delete", "POST", { ids }),
  deleteChat: (id) =>
    request("/api/chats/" + encodeURIComponent(id), { method: "DELETE" }),
  createChat: (agentId, folder_id = "") =>
    request("/api/chats", {
      method: "POST",
      body: JSON.stringify({ agent_id: agentId || null, folder_id }),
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
  chat: (text, chatId, agentId, webSearch, session_id, onDelta, onStart) =>
    streamChat(
      {
        text,
        chat_id: chatId,
        agent_id: agentId || null,
        web_search: webSearch,
        session_id,
      },
      onDelta,
      onStart,
    ),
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
