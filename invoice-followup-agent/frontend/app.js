(() => {
  "use strict";

  let invoices = [];
  let outbox = [];
  let escalations = [];
  let reminderTotal = 0;
  let connected = false;
  let scanning = false;
  let currentPage = 1;
  const pageSize = 5;

  const byId = (id) => document.getElementById(id);
  const apiBase = new URLSearchParams(location.search).get("api") || "";
  const endpoint = (path) => `${apiBase.replace(/\/$/, "")}/${path}`;
  const escapeHtml = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[char]);
  const money = (value) => new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 }).format(Number(value) || 0);

  function setDate() {
    const date = new Intl.DateTimeFormat("en-US", { weekday: "long", month: "long", day: "numeric", year: "numeric" }).format(new Date());
    const target = document.querySelector(".eyebrow");
    if (target) target.innerHTML = `<span class="eyebrow-line"></span>${escapeHtml(date.toUpperCase())}`;
  }

  function invoiceStatus(invoice) {
    const raw = String(invoice.status || "OVERDUE").toUpperCase();
    if (raw.includes("ESCALAT") || raw.includes("REVIEW") || raw.includes("DISPUT")) return { label: "Needs review", className: "badge-review" };
    if (raw.includes("PAID") || raw.includes("CLOSED") || raw.includes("RESOLVED")) return { label: "Paid", className: "badge-paid" };
    if (raw.includes("REMINDER") || Number(invoice.reminder_count) > 0) return { label: "Reminded", className: "badge-reminded" };
    return { label: "Overdue", className: "badge-overdue" };
  }

  function visibleInvoices() {
    const query = byId("invoice-search").value.trim().toLowerCase();
    const filter = byId("invoice-filter").value;
    return invoices.filter((invoice) => {
      const state = invoiceStatus(invoice);
      const matchesQuery = !query || [invoice.client_name, invoice.client_email, invoice.invoice_id].some((value) => String(value || "").toLowerCase().includes(query));
      const matchesFilter = filter === "all" ||
        (filter === "overdue" && Number(invoice.days_overdue) > 0 && !["PAID", "RESOLVED"].includes(String(invoice.status).toUpperCase())) ||
        (filter === "reminded" && state.label === "Reminded") ||
        (filter === "review" && state.label === "Needs review");
      return matchesQuery && matchesFilter;
    });
  }

  function renderInvoices() {
    const rows = visibleInvoices();
    const body = byId("invoice-rows");
    const pageCount = Math.max(1, Math.ceil(rows.length / pageSize));
    currentPage = Math.min(currentPage, pageCount);
    const pageRows = rows.slice((currentPage - 1) * pageSize, currentPage * pageSize);
    if (!rows.length) {
      body.innerHTML = '<tr><td colspan="6"><div class="empty-state">No invoices match your search.</div></td></tr>';
    } else {
      body.innerHTML = pageRows.map((invoice) => {
        const status = invoiceStatus(invoice);
        const days = Number(invoice.days_overdue ?? invoice.overdue_days ?? 0);
        const clientName = invoice.client_name || invoice.client || "Unknown client";
        const initials = invoice.initials || clientName.split(/\s+/).slice(0, 2).map((part) => part[0]).join("").toUpperCase();
        const bg = invoice.color || "#edf2ed";
        const email = invoice.client_email || invoice.email || "";
        return `<tr>
          <td><div class="client-cell"><span class="client-avatar" style="background:${escapeHtml(bg)}">${escapeHtml(initials)}</span><span class="client-meta"><strong>${escapeHtml(clientName)}</strong><small>${escapeHtml(email)}</small></span></div></td>
          <td><span class="invoice-code">${escapeHtml(invoice.invoice_id || invoice.id || "—")}</span></td>
          <td class="amount-cell">${money(invoice.amount)}</td>
          <td class="days-cell ${days >= 60 ? "critical-days" : ""}">${days} days</td>
          <td><span class="badge ${status.className}">${status.label}</span></td>
          <td><button class="icon-button row-menu" aria-label="Options for ${escapeHtml(invoice.invoice_id || "invoice")}" data-invoice="${escapeHtml(invoice.invoice_id || invoice.id || "")}"><svg viewBox="0 0 24 24"><circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/></svg></button></td>
        </tr>`;
      }).join("");
    }
    byId("invoice-count").textContent = String(invoices.length);
    byId("nav-overdue-count").textContent = String(invoices.filter((invoice) =>
      Number(invoice.days_overdue) > 0 && !["PAID", "RESOLVED"].includes(String(invoice.status).toUpperCase())
    ).length);
    const firstRow = rows.length ? (currentPage - 1) * pageSize + 1 : 0;
    const lastRow = Math.min(currentPage * pageSize, rows.length);
    byId("table-range").textContent = rows.length ? `Showing ${firstRow}-${lastRow} of ${rows.length} invoices` : "Showing 0 invoices";
    byId("pagination").innerHTML = `
      <button aria-label="Previous page" data-page="${currentPage - 1}" ${currentPage === 1 ? "disabled" : ""}>‹</button>
      ${Array.from({ length: pageCount }, (_, index) => {
        const page = index + 1;
        return `<button class="page-number ${page === currentPage ? "active-page" : ""}" aria-label="Page ${page}" aria-current="${page === currentPage ? "page" : "false"}" data-page="${page}">${page}</button>`;
      }).join("")}
      <button aria-label="Next page" data-page="${currentPage + 1}" ${currentPage === pageCount ? "disabled" : ""}>›</button>`;
  }

  function renderReviews() {
    const list = byId("review-list");
    if (!escalations.length) {
      list.innerHTML = '<div class="empty-state">You’re all caught up. No invoices need review.</div>';
    } else {
      list.innerHTML = escalations.map((item) => {
        const high = String(item.risk_level || item.priority || "").toUpperCase() === "HIGH" || Number(item.amount) > 5000 || Number(item.days_overdue) >= 60;
        const reason = item.reason || item.description || (high ? "High risk · human review required" : "Agent is holding for approval");
        const resolveButton = item.esc_id
          ? `<button class="resolve-escalation" type="button" data-escalation="${escapeHtml(item.esc_id)}">Resolve</button>`
          : "";
        return `<div class="review-item"><span class="review-alert ${high ? "urgent" : ""}"><svg viewBox="0 0 24 24"><path d="M12 3.5 21 20H3l9-16.5Z"/><path d="M12 9v4.5M12 17h.01"/></svg></span><span class="review-copy"><strong>${escapeHtml(item.client_name || item.client || "Invoice")} · ${escapeHtml(item.invoice_id || item.id || "")}</strong><small>${escapeHtml(reason)}</small></span><span class="review-amount">${money(item.amount)}</span>${resolveButton}</div>`;
      }).join("");
    }
    byId("review-count").textContent = String(escalations.length);
    byId("metric-escalations").textContent = String(escalations.length);
    byId("nav-escalation-count").textContent = String(escalations.length);
  }

  function renderOutbox() {
    const list = byId("outbox-list");
    if (!outbox.length) {
      list.innerHTML = '<div class="empty-state">No reminder emails have been sent yet.</div>';
    } else {
      list.innerHTML = outbox.slice(0, 6).map((email) => {
        const name = email.client_name || email.client || email.recipient || "Client";
        const tone = email.tone || email.action_taken || email.subject || "Payment reminder";
        const when = email.sent_at || email.timestamp || email.created_at || "Recently";
        const initials = email.initials || name.split(/\s+/).slice(0, 2).map((part) => part[0]).join("").toUpperCase();
        return `<div class="outbox-item"><span class="mail-avatar">${escapeHtml(initials)}</span><span class="outbox-copy"><strong>${escapeHtml(name)} <span style="font-weight:500;color:#89958d">· ${escapeHtml(tone)}</span></strong><small>${escapeHtml(email.invoice_id || email.invoice || "Reminder sent")} · ${escapeHtml(when)}</small></span><span class="sent-check"><svg viewBox="0 0 24 24"><path d="m5 12 4 4L19 6"/></svg></span></div>`;
      }).join("");
    }
    byId("outbox-count").textContent = String(outbox.length);
    byId("metric-reminders").textContent = String(reminderTotal);
  }

  function renderMetrics() {
    const overdue = invoices.filter((invoice) =>
      Number(invoice.days_overdue) > 0 && !["PAID", "CLOSED", "RESOLVED"].includes(String(invoice.status || "").toUpperCase())
    ).length;
    const balance = invoices.filter((invoice) => !["PAID", "CLOSED", "RESOLVED"].includes(String(invoice.status || "").toUpperCase())).reduce((sum, invoice) => sum + (Number(invoice.amount) || 0), 0);
    byId("metric-overdue").textContent = String(overdue);
    byId("metric-balance").textContent = money(balance);
  }

  function renderTrace(events) {
    if (!Array.isArray(events) || !events.length) return;
    const icon = '<svg viewBox="0 0 24 24"><path d="m5 12 4 4L19 6"/></svg>';
    byId("trace-list").innerHTML = events.slice(-5).map((event) => {
      const phase = String(event.phase || event.type || event.action || "OBSERVATION").toUpperCase();
      const output = typeof event.output === "string" ? event.output : JSON.stringify(event.output || event.message || event);
      const tool = event.tool_name ? `${event.tool_name} · ` : "";
      const warning = phase.includes("GUARD") || phase.includes("ESCALAT") || phase.includes("HITL");
      const title = phase.replaceAll("_", " ").toLowerCase().replace(/^\w/, (letter) => letter.toUpperCase());
      const time = event.timestamp ? new Date(event.timestamp).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) : "";
      return `<div class="trace-item"><span class="trace-step ${warning ? "step-warn" : "step-done"}">${icon}</span><div><strong>${escapeHtml(title)}${tool ? ` · ${escapeHtml(event.tool_name)}` : ""}</strong><p>${escapeHtml(output.slice(0, 95))}</p></div><time>${escapeHtml(time)}</time></div>`;
    }).join("");
    byId("trace-status").textContent = "Scan complete";
  }

  function render() {
    renderInvoices();
    renderReviews();
    renderOutbox();
    renderMetrics();
  }

  function normalizeState(payload) {
    const data = payload?.data || payload?.dashboard || payload;
    const foundInvoices = data.invoices || data.overdue_invoices || data.open_invoices;
    const foundOutbox = data.sent_emails || data.sent_outbox || data.followup_logs || data.emails;
    const foundEscalations = data.escalations || data.pending_escalations || data.approvals;
    if (Array.isArray(foundInvoices)) invoices = foundInvoices.map((item) => ({
      ...item,
      client_name: item.client_name || item.name || item.client?.name || item.client,
      client_email: item.client_email || item.email || item.client?.email
    }));
    if (Array.isArray(foundOutbox)) outbox = foundOutbox.map((item) => ({
      ...item,
      client_name: item.client_name || item.name || item.client?.name || item.client
    }));
    const totalReminders = data.total_reminders ?? data.reminder_total ?? data.reminder_count;
    if (Number.isFinite(Number(totalReminders))) reminderTotal = Number(totalReminders);
    else if (Array.isArray(foundOutbox)) reminderTotal = foundOutbox.length;
    if (Array.isArray(foundEscalations)) escalations = foundEscalations.map((item) => ({
      ...item,
      client_name: item.client_name || item.name || item.client?.name || item.client
    }));
  }

  async function request(path, { timeoutMs = 30000, ...options } = {}) {
    const response = await fetch(endpoint(path), {
      ...options,
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      signal: AbortSignal.timeout(timeoutMs)
    });
    if (!response.ok) throw new Error(`Request failed (${response.status})`);
    const text = await response.text();
    return text ? JSON.parse(text) : {};
  }

  async function loadDashboard() {
    if (location.protocol === "file:") return;
    try {
      const state = await request("dashboard-state");
      normalizeState(state);
      connected = true;
      byId("connection-label").textContent = "Connected";
      if (!scanning) {
        byId("trace-status").textContent = "Connected to finance database";
        byId("trace-list").innerHTML = '<div class="empty-state">Connected to finance database · SQLite</div>';
      }
      render();
      if (Array.isArray(state.trace)) renderTrace(state.trace);
    } catch {
      connected = false;
      byId("connection-label").textContent = "API unavailable";
      byId("trace-status").textContent = "Could not connect to the backend";
    }
  }

  function toast(message, error = false) {
    const element = document.createElement("div");
    element.className = `toast${error ? " error" : ""}`;
    element.innerHTML = `<span class="toast-icon"><svg viewBox="0 0 24 24"><path d="${error ? "M12 8v5M12 16h.01" : "m5 12 4 4L19 6"}"/></svg></span><span></span>`;
    element.querySelector("span:last-child").textContent = message;
    byId("toast-region").appendChild(element);
    window.setTimeout(() => element.remove(), 3600);
  }

  function setScanning(value) {
    scanning = value;
    const button = byId("scan-button");
    button.disabled = value;
    if (value) {
      button.innerHTML = '<span class="loading-spinner" aria-hidden="true"></span><span>Scanning invoices…</span>';
      byId("trace-status").textContent = "Agent is scanning";
    } else {
      button.innerHTML = '<svg viewBox="0 0 24 24"><path d="M4 7V4h3M17 4h3v3M20 17v3h-3M7 20H4v-3M8 12h8M12 8v8"/></svg><span>Run agent scan</span>';
    }
  }

  async function runScan() {
    if (scanning) return;
    setScanning(true);
    try {
      const result = await request("run-agent", { method: "POST", body: JSON.stringify({}), timeoutMs: 120000 });
      const trace = result.trace || result.steps || result.reasoning_trace;
      if (result.dashboard || result.invoices || result.data) normalizeState(result);
      if (Array.isArray(trace)) renderTrace(trace);
      render();
      if (!Array.isArray(trace)) {
        byId("trace-status").textContent = "Scan complete";
        toast("Agent scan completed.");
      } else {
        toast(result.mode === "offline_rules"
          ? "Offline rules scan completed. Add a provider API key to enable the AI agent."
          : "AI agent scan completed. Review the trace and held invoices.");
      }
      await loadDashboard();
    } catch (error) {
      connected = false;
      byId("connection-label").textContent = "API unavailable";
      byId("trace-status").textContent = "Agent scan failed";
      toast(`Agent scan failed: ${error.message}`, true);
    } finally {
      setScanning(false);
    }
  }

  async function resetDemo() {
    if (scanning) return;
    try {
      await request("reset-db", { method: "POST", body: JSON.stringify({}) });
      await loadDashboard();
      if (!connected) throw new Error("Backend connection was lost after resetting the database.");
      byId("trace-status").textContent = "Demo data restored";
      byId("trace-list").innerHTML = `
        <div class="trace-item"><span class="trace-step step-done"><svg viewBox="0 0 24 24"><path d="m5 12 4 4L19 6"/></svg></span><div><strong>Connected to finance database</strong><p>SQLite · finance.db</p></div><time>now</time></div>
        <div class="trace-item"><span class="trace-step step-idle"><svg viewBox="0 0 24 24"><path d="M12 7v5l3 2"/></svg></span><div><strong>Waiting for your next scan</strong><p>Agent actions require your approval</p></div></div>`;
      render();
      toast("Database reset and sample invoices restored.");
    } catch (error) {
      toast(`Could not reset the backend database: ${error.message}`, true);
    }
  }

  async function resolveEscalation(button) {
    button.disabled = true;
    try {
      await request(`escalations/${encodeURIComponent(button.dataset.escalation)}/resolve`, {
        method: "POST",
        body: JSON.stringify({})
      });
      await loadDashboard();
      if (!connected) throw new Error("Could not reload the dashboard after resolving the escalation.");
      toast("Escalation resolved.");
    } catch (error) {
      button.disabled = false;
      toast(`Could not resolve escalation: ${error.message}`, true);
    }
  }

  function bindEvents() {
    byId("scan-button").addEventListener("click", runScan);
    byId("reset-button").addEventListener("click", resetDemo);
    byId("invoice-search").addEventListener("input", () => {
      currentPage = 1;
      renderInvoices();
    });
    byId("invoice-filter").addEventListener("change", () => {
      currentPage = 1;
      renderInvoices();
    });
    byId("pagination").addEventListener("click", (event) => {
      const button = event.target.closest("button[data-page]");
      if (!button || button.disabled) return;
      currentPage = Number(button.dataset.page);
      renderInvoices();
    });
    byId("review-list").addEventListener("click", (event) => {
      const button = event.target.closest(".resolve-escalation");
      if (button) resolveEscalation(button);
    });
    byId("view-all-invoices").addEventListener("click", () => {
      byId("invoice-filter").value = "all";
      byId("invoice-search").value = "";
      currentPage = 1;
      renderInvoices();
      byId("invoices").scrollIntoView({ behavior: "smooth", block: "start" });
    });
    byId("view-outbox").addEventListener("click", () => byId("outbox").scrollIntoView({ behavior: "smooth", block: "start" }));
    byId("review-all").addEventListener("click", () => {
      byId("escalations").scrollIntoView({ behavior: "smooth", block: "center" });
      toast(escalations.length ? `${escalations.length} invoice(s) are waiting for an accountant to review.` : "No invoices are waiting for review.");
    });
    document.querySelectorAll("[data-nav]").forEach((link) => link.addEventListener("click", () => {
      document.querySelectorAll("[data-nav]").forEach((item) => item.classList.remove("active"));
      link.classList.add("active");
      byId("sidebar").classList.remove("mobile-open");
    }));
    byId("menu-toggle").addEventListener("click", () => byId("sidebar").classList.toggle("mobile-open"));
    document.addEventListener("click", (event) => {
      if (window.innerWidth <= 650 && !event.target.closest("#sidebar") && !event.target.closest("#menu-toggle")) {
        byId("sidebar").classList.remove("mobile-open");
      }
    });
  }

  setDate();
  bindEvents();
  render();
  loadDashboard();
})();
