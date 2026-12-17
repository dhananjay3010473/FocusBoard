const state = {
  mode: "login",
  token: localStorage.getItem("focusboard_token") || "",
  user: null,
  tasks: [],
  view: "board",
  theme: localStorage.getItem("focusboard_theme") || "light",
};

const STATUS_LABELS = {
  todo: "To Do",
  in_progress: "In Progress",
  done: "Done",
};

const el = (id) => document.getElementById(id);

function applyTheme(theme) {
  document.documentElement.setAttribute("data-theme", theme);
  localStorage.setItem("focusboard_theme", theme);
  state.theme = theme;
}

function showToast(message) {
  const toast = document.createElement("div");
  toast.className = "toast";
  toast.textContent = message;
  el("toast-container").appendChild(toast);
  setTimeout(() => toast.remove(), 3000);
}

async function apiRequest(path, options = {}) {
  const headers = {
    "Content-Type": "application/json",
    ...(options.headers || {}),
  };
  if (state.token) {
    headers.Authorization = `Bearer ${state.token}`;
  }

  const response = await fetch(path, {
    ...options,
    headers,
  });

  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    if (response.status === 401 && state.token && !path.startsWith("/api/auth/login")) {
      signOut(false);
    }
    throw new Error(data.error || "Request failed.");
  }
  return data;
}

function setAuthMode(mode) {
  state.mode = mode;
  const isRegister = mode === "register";
  el("tab-login").classList.toggle("active", !isRegister);
  el("tab-register").classList.toggle("active", isRegister);
  el("tab-login").setAttribute("aria-selected", String(!isRegister));
  el("tab-register").setAttribute("aria-selected", String(isRegister));
  el("name-field").classList.toggle("hidden", !isRegister);
  el("auth-submit").textContent = isRegister ? "Create Account" : "Sign In";
  el("auth-error").classList.add("hidden");
}

function showWorkspace(visible) {
  el("auth-view").classList.toggle("hidden", visible);
  el("app-view").classList.toggle("hidden", !visible);
}

function signOut(notify = true) {
  state.token = "";
  state.user = null;
  state.tasks = [];
  localStorage.removeItem("focusboard_token");
  showWorkspace(false);
  if (notify) {
    showToast("Signed out.");
  }
}

async function loadDashboard() {
  const params = new URLSearchParams();
  const status = el("filter-status").value;
  const priority = el("filter-priority").value;
  const search = el("filter-search").value.trim();

  if (status) params.set("status", status);
  if (priority) params.set("priority", priority);
  if (search) params.set("search", search);

  const query = params.toString() ? `?${params.toString()}` : "";
  const [tasksRes, statsRes] = await Promise.all([
    apiRequest(`/api/tasks${query}`),
    apiRequest("/api/tasks/stats"),
  ]);

  state.tasks = tasksRes.tasks || [];
  renderStats(statsRes.stats);
  renderTasks();
}

function renderStats(stats) {
  if (!stats) return;
  el("stat-total").textContent = String(stats.total);
  el("stat-todo").textContent = String(stats.by_status.todo);
  el("stat-progress").textContent = String(stats.by_status.in_progress);
  el("stat-done").textContent = String(stats.by_status.done);

  const overdueEl = el("stat-overdue");
  if (stats.overdue > 0) {
    overdueEl.textContent = `${stats.overdue} overdue`;
    overdueEl.classList.remove("hidden");
  } else {
    overdueEl.classList.add("hidden");
  }
}

function isTaskOverdue(task) {
  if (!task.due_date || task.status === "done") return false;
  const today = new Date().toISOString().slice(0, 10);
  return task.due_date < today;
}

function createTaskCard(task) {
  const card = document.createElement("article");
  card.className = "task-card";

  const top = document.createElement("div");
  top.className = "task-card-top";

  const title = document.createElement("h4");
  title.className = "task-title";
  title.textContent = task.title;
  top.appendChild(title);
  card.appendChild(top);

  if (task.description) {
    const desc = document.createElement("p");
    desc.className = "task-desc";
    desc.textContent = task.description;
    card.appendChild(desc);
  }

  const meta = document.createElement("div");
  meta.className = "task-meta";

  const priorityBadge = document.createElement("span");
  priorityBadge.className = `badge badge-${task.priority}`;
  priorityBadge.textContent = task.priority;
  meta.appendChild(priorityBadge);

  if (state.view === "list") {
    const statusBadge = document.createElement("span");
    statusBadge.className = "badge badge-status";
    statusBadge.textContent = STATUS_LABELS[task.status] || task.status;
    meta.appendChild(statusBadge);
  }

  if (task.due_date) {
    const due = document.createElement("span");
    due.className = `due-label${isTaskOverdue(task) ? " overdue" : ""}`;
    due.textContent = `Due ${task.due_date}`;
    meta.appendChild(due);
  }
  card.appendChild(meta);

  const actions = document.createElement("div");
  actions.className = "task-actions";

  const statusSelect = document.createElement("select");
  statusSelect.className = "status-select";
  statusSelect.setAttribute("aria-label", `Change status for ${task.title}`);
  for (const [value, label] of Object.entries(STATUS_LABELS)) {
    const opt = document.createElement("option");
    opt.value = value;
    opt.textContent = label;
    opt.selected = task.status === value;
    statusSelect.appendChild(opt);
  }
  statusSelect.addEventListener("change", () => quickUpdateStatus(task.id, statusSelect.value));

  const btnGroup = document.createElement("div");
  btnGroup.className = "action-group";

  const editBtn = document.createElement("button");
  editBtn.type = "button";
  editBtn.className = "btn-sm";
  editBtn.textContent = "Edit";
  editBtn.addEventListener("click", () => openTaskModal(task));

  const delBtn = document.createElement("button");
  delBtn.type = "button";
  delBtn.className = "btn-danger-sm";
  delBtn.textContent = "Delete";
  delBtn.addEventListener("click", () => removeTask(task.id));

  btnGroup.append(editBtn, delBtn);
  actions.append(statusSelect, btnGroup);
  card.appendChild(actions);

  return card;
}

function renderTasks() {
  const container = el("tasks-container");
  container.innerHTML = "";

  if (state.view === "list") {
    const list = document.createElement("div");
    list.className = "task-list";
    if (state.tasks.length === 0) {
      const empty = document.createElement("p");
      empty.className = "empty-state";
      empty.textContent = "No tasks match your current filters.";
      list.appendChild(empty);
    } else {
      state.tasks.forEach((task) => list.appendChild(createTaskCard(task)));
    }
    container.appendChild(list);
    return;
  }

  const board = document.createElement("div");
  board.className = "board-grid";

  for (const [statusKey, label] of Object.entries(STATUS_LABELS)) {
    const column = document.createElement("section");
    column.className = "board-column";

    const colTasks = state.tasks.filter((task) => task.status === statusKey);

    const header = document.createElement("div");
    header.className = "column-header";
    const heading = document.createElement("h3");
    heading.textContent = label;
    const count = document.createElement("span");
    count.className = "count-badge";
    count.textContent = String(colTasks.length);
    header.append(heading, count);

    const stack = document.createElement("div");
    stack.className = "task-stack";

    if (colTasks.length === 0) {
      const empty = document.createElement("p");
      empty.className = "empty-state";
      empty.textContent = "Nothing here yet.";
      stack.appendChild(empty);
    } else {
      colTasks.forEach((task) => stack.appendChild(createTaskCard(task)));
    }

    column.append(header, stack);
    board.appendChild(column);
  }

  container.appendChild(board);
}

async function quickUpdateStatus(taskId, status) {
  try {
    await apiRequest(`/api/tasks/${taskId}`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    });
    showToast("Status updated.");
    await loadDashboard();
  } catch (err) {
    showToast(err.message);
  }
}

async function removeTask(taskId) {
  try {
    await apiRequest(`/api/tasks/${taskId}`, { method: "DELETE" });
    showToast("Task deleted.");
    await loadDashboard();
  } catch (err) {
    showToast(err.message);
  }
}

function openTaskModal(task = null) {
  el("task-id").value = task ? String(task.id) : "";
  el("modal-title").textContent = task ? "Edit Task" : "New Task";
  el("task-title").value = task ? task.title : "";
  el("task-desc").value = task ? task.description : "";
  el("task-status").value = task ? task.status : "todo";
  el("task-priority").value = task ? task.priority : "medium";
  el("task-due").value = task && task.due_date ? task.due_date : "";
  el("task-error").classList.add("hidden");
  el("task-modal").classList.remove("hidden");
  el("task-title").focus();
}

function closeTaskModal() {
  el("task-modal").classList.add("hidden");
}

function bindEvents() {
  el("tab-login").addEventListener("click", () => setAuthMode("login"));
  el("tab-register").addEventListener("click", () => setAuthMode("register"));

  el("auth-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const errorEl = el("auth-error");
    errorEl.classList.add("hidden");

    const payload = {
      email: el("auth-email").value.trim(),
      password: el("auth-password").value,
    };
    if (state.mode === "register") {
      payload.name = el("auth-name").value.trim();
    }

    try {
      const endpoint = state.mode === "register" ? "/api/auth/register" : "/api/auth/login";
      const data = await apiRequest(endpoint, {
        method: "POST",
        body: JSON.stringify(payload),
      });
      state.token = data.token;
      state.user = data.user;
      localStorage.setItem("focusboard_token", data.token);
      el("user-greeting").textContent = `Signed in as ${data.user.name}`;
      el("auth-form").reset();
      showWorkspace(true);
      await loadDashboard();
    } catch (err) {
      errorEl.textContent = err.message;
      errorEl.classList.remove("hidden");
    }
  });

  el("logout-btn").addEventListener("click", () => signOut(true));
  el("theme-toggle").addEventListener("click", () => {
    applyTheme(state.theme === "dark" ? "light" : "dark");
  });

  el("new-task-btn").addEventListener("click", () => openTaskModal());
  el("modal-close").addEventListener("click", closeTaskModal);
  el("modal-cancel").addEventListener("click", closeTaskModal);

  el("task-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const errorEl = el("task-error");
    errorEl.classList.add("hidden");

    const taskId = el("task-id").value;
    const payload = {
      title: el("task-title").value.trim(),
      description: el("task-desc").value.trim(),
      status: el("task-status").value,
      priority: el("task-priority").value,
      due_date: el("task-due").value || null,
    };

    try {
      if (taskId) {
        await apiRequest(`/api/tasks/${taskId}`, {
          method: "PATCH",
          body: JSON.stringify(payload),
        });
        showToast("Task updated.");
      } else {
        await apiRequest("/api/tasks", {
          method: "POST",
          body: JSON.stringify(payload),
        });
        showToast("Task created.");
      }
      closeTaskModal();
      await loadDashboard();
    } catch (err) {
      errorEl.textContent = err.message;
      errorEl.classList.remove("hidden");
    }
  });

  el("filter-search").addEventListener("input", () => loadDashboard().catch(() => {}));
  el("filter-status").addEventListener("change", () => loadDashboard().catch(() => {}));
  el("filter-priority").addEventListener("change", () => loadDashboard().catch(() => {}));

  el("view-board").addEventListener("click", () => {
    state.view = "board";
    el("view-board").classList.add("active");
    el("view-list").classList.remove("active");
    renderTasks();
  });

  el("view-list").addEventListener("click", () => {
    state.view = "list";
    el("view-list").classList.add("active");
    el("view-board").classList.remove("active");
    renderTasks();
  });
}

async function bootstrap() {
  applyTheme(state.theme);
  bindEvents();

  if (!state.token) {
    showWorkspace(false);
    return;
  }

  try {
    const me = await apiRequest("/api/auth/me");
    state.user = me.user;
    el("user-greeting").textContent = `Signed in as ${me.user.name}`;
    showWorkspace(true);
    await loadDashboard();
  } catch {
    signOut(false);
  }
}

bootstrap();
