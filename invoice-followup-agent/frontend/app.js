(() => {
  "use strict";

  const demoInvoices = [
    { invoice_id: "INV-2025-084", client_name: "Acme Studio", client_email: "accounts@acmestudio.co", client_id: "acme", amount: 1200, days_overdue: 35, status: "OVERDUE", reliability_score: 94, initials: "AS", color: "#eaf1e9", history: "Usually pays on time" },
    { invoice_id: "INV-2025-079", client_name: "Northstar Labs", client_email: "finance@northstarlabs.io", client_id: "northstar", amount: 2500, days_overdue: 40, status: "REMINDER_1_SENT", reliability_score: 62, initials: "NL", color: "#eef0f8", history: "3 late payments this year" },
    { invoice_id: "INV-2025-071", client_name: "Pine & Co.", client_email: "billing@pineandco.com", client_id: "pine", amount: 4850, days_overdue: 52, status: "OVERDUE", reliability_score: 78, initials: "PC", color: "#f5eee8", history: "One previous reminder" },
    { invoice_id: "INV-2025-068", client_name: "Vertex Digital", client_email: "ap@vertexdigital.com", client_id: "vertex", amount: 8500, days_overdue: 65, status: "ESCALATED", reliability_score: 70, initials: "VD", color: "#f2eaf0", history: "High-value invoice" },
    { invoice_id: "INV-2025-063", client_name: "Juniper Works", client_email: "payables@juniperworks.co", client_id: "juniper", amount: 760, days_overdue: 32, status: "OVERDUE", reliability_score: 91, initials: "JW", color: "#eaf0f3", history: "Reliable payment history" },
    { invoice_id: "INV-2025-059", client_name: "Morrow Goods", client_email: "accounts@morrowgoods.com", client_id: "morrow", amount: 3950, days_overdue: 48, status: "REMINDER_1_SENT", reliability_score: 66, initials: "MG", color: "#f2eee5", history: "Often pays after reminders" },
    { invoice_id: "INV-2025-052", client_name: "Fieldwork Design", client_email: "finance@fieldwork.design", client_id: "fieldwork", amount: 1320, days_overdue: 37, status: "OVERDUE", reliability_score: 88, initials: "FD", color: "#edf0e7", history: "Usually pays on time" },
    { invoice_id: "INV-2025-047", client_name: "Atlas Supply", client_email: "ar@atlassupply.com", client_id: "atlas", amount: 1600, days_overdue: 61, status: "ESCALATED", reliability_score: 54, initials: "AT", color: "#f5eae7", history: "Payment dispute reported" }
  ];

  const demoOutbox = [
    { client_name: "Northstar Labs", invoice_id: "INV-2025-079", tone: "Firm reminder", sent_at: "Today, 9:41 AM", initials: "NL" },
    { client_name: "Morrow Goods", invoice_id: "INV-2025-059", tone: "Polite reminder", sent_at: "Today, 9:40 AM", initials: "MG" },
    { client_name: "Pine & Co.", invoice_id: "INV-2025-071", tone: "Polite reminder", sent_at: "Yesterday, 2:16 PM", initials: "PC" }
  ];

  const demoEscalations = [
    { invoice_id: "INV-2025-084", client_name: "Acme Studio", amount: 1200, days_overdue: 35, risk_level: "MEDIUM", reason: "Reminder ready for your approval" },
    { invoice_id: "INV-2025-068", client_name: "Vertex Digital", amount: 8500, days_overdue: 65, risk_level: "HIGH", reason: "High-value invoice · exceeds $5,000 limit" }
  ];

  function clone(value) {
    return JSON.parse(JSON.stringify(value));
  }

  let invoices = clone(demoInvoices);
  let outbox = clone(demoOutbox);
  let escalations = clone(demoEscalations);
  let reminderTotal = 12;
  let connected = false;
  let scanning = false;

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
    if (raw.includes("PAID") || raw.includes("CLOSED")) return { label: "Paid", className: "badge-paid" };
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
        (filter === "overdue" && state.label === "Overdue") ||
        (filter === "reminded" && state.label === "Reminded") ||
        (filter === "review" && state.label === "Needs review");
      return matchesQuery && matchesFilter;
    });
  }

  function renderInvoices() {
    const rows = visibleInvoices();
    const body = byId("invoice-rows");
    if (!rows.length) {
      body.innerHTML = '<tr><td colspan="6"><div class="empty-state">No invoices match your search.</div></td></tr>';
    } else {
      body.innerHTML = rows.slice(0, 5).map((invoice) => {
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
    byId("nav-overdue-count").textContent = String(invoices.filter((invoice) => invoiceStatus(invoice).label === "Overdue").length);
    byId("table-range").textContent = rows.length ? `Showing ${Math.min(rows.length, 5)} of ${rows.length} invoices` : "Showing 0 invoices";
    body.querySelectorAll(".row-menu").forEach((button) => button.addEventListener("click", () => toast(`${button.dataset.invoice} · invoice actions are available in the connected backend.`)));
  }

  function renderReviews() {
    const list = byId("review-list");
    if (!escalations.length) {
      list.innerHTML = '<div class="empty-state">You’re all caught up. No invoices need review.</div>';
    } else {
      list.innerHTML = escalations.slice(0, 3).map((item) => {
        const high = String(item.risk_level || item.priority || "").toUpperCase() === "HIGH" || Number(item.amount) > 5000 || Number(item.days_overdue) >= 60;
        const reason = item.reason || item.description || (high ? "High risk · human review required" : "Agent is holding for approval");
        return `<div class="review-item"><span class="review-alert ${high ? "urgent" : ""}"><svg viewBox="0 0 24 24"><path d="M12 3.5 21 20H3l9-16.5Z"/><path d="M12 9v4.5M12 17h.01"/></svg></span><span class="review-copy"><strong>${escapeHtml(item.client_name || item.client || "Invoice")} · ${escapeHtml(item.invoice_id || item.id || "")}</strong><small>${escapeHtml(reason)}</small></span><span class="review-amount">${money(item.amount)}</span></div>`;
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
    const overdue = invoices.filter((invoice) => !["PAID", "CLOSED"].includes(String(invoice.status || "").toUpperCase())).length;
    const balance = invoices.filter((invoice) => !["PAID", "CLOSED"].includes(String(invoice.status || "").toUpperCase())).reduce((sum, invoice) => sum + (Number(invoice.amount) || 0), 0);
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

  async function request(path, options = {}) {
    const response = await fetch(endpoint(path), {
      ...options,
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      signal: AbortSignal.timeout(4500)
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
      byId("trace-status").textContent = "Connected to finance database";
      render();
      if (Array.isArray(state.trace)) renderTrace(state.trace);
    } catch {
      connected = false;
      byId("connection-label").textContent = "Demo mode";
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

  function demoScan() {
    const newlySent = invoices.filter((invoice) => invoiceStatus(invoice).label === "Overdue" && Number(invoice.days_overdue) >= 31 && Number(invoice.days_overdue) <= 45 && Number(invoice.amount) <= 5000).slice(0, 2);
    newlySent.forEach((invoice) => {
      invoice.status = "REMINDER_1_SENT";
      invoice.reminder_count = (Number(invoice.reminder_count) || 0) + 1;
      outbox.unshift({
        client_name: invoice.client_name,
        invoice_id: invoice.invoice_id,
        tone: "Polite reminder",
        sent_at: "Just now",
        initials: invoice.initials
      });
    });
    invoices.forEach((invoice) => {
      const needsReview = Number(invoice.days_overdue) >= 60 || Number(invoice.amount) > 5000 || String(invoice.status).toUpperCase().includes("DISPUT");
      if (needsReview && !escalations.some((item) => item.invoice_id === invoice.invoice_id)) {
        escalations.push({ invoice_id: invoice.invoice_id, client_name: invoice.client_name, amount: invoice.amount, days_overdue: invoice.days_overdue, risk_level: "HIGH", reason: "Held for human review · safety threshold reached" });
      }
    });
    reminderTotal += newlySent.length;
    const steps = [
      { phase: "OBSERVATION", output: `Checked ${invoices.length} open invoices · ${invoices.length} past the 30-day threshold` },
      ...newlySent.map((invoice) => ({ phase: "TOOL_CALL", tool_name: "send_reminder_email", output: `Polite reminder prepared for ${invoice.client_name} (${invoice.invoice_id})` })),
      { phase: "GUARDRAIL", output: `${escalations.length} invoice(s) held for human review; no autonomous email sent to high-risk accounts` },
      { phase: "FINAL_ACTION", output: "Scan complete · reminder actions logged in demo outbox" }
    ];
    renderTrace(steps);
    render();
    byId("trace-status").textContent = "Scan complete · demo";
    toast(newlySent.length ? `${newlySent.length} demo reminders added to the outbox. High-risk invoices remain held for review.` : "Scan complete. High-risk invoices remain held for human review.");
  }

  async function runScan() {
    if (scanning) return;
    setScanning(true);
    try {
      if (!connected) {
        await new Promise((resolve) => window.setTimeout(resolve, 750));
        demoScan();
        return;
      }
      const result = await request("run-agent", { method: "POST", body: JSON.stringify({}) });
      const trace = result.trace || result.steps || result.reasoning_trace;
      if (result.dashboard || result.invoices || result.data) normalizeState(result);
      if (Array.isArray(trace)) renderTrace(trace);
      render();
      if (!Array.isArray(trace)) {
        byId("trace-status").textContent = "Scan complete";
        toast("Agent scan completed.");
      } else {
        toast("Agent scan completed. Review the trace and held invoices.");
      }
      await loadDashboard();
    } catch (error) {
      connected = false;
      byId("connection-label").textContent = "Demo mode";
      toast(`Could not reach the agent API (${error.message}). Showing a simulated scan.`, true);
      demoScan();
    } finally {
      setScanning(false);
    }
  }

  async function resetDemo() {
    if (scanning) return;
    try {
      if (connected) await request("reset-db", { method: "POST", body: JSON.stringify({}) });
      invoices = clone(demoInvoices);
      outbox = clone(demoOutbox);
      escalations = clone(demoEscalations);
      reminderTotal = 12;
      byId("trace-status").textContent = connected ? "Demo data restored" : "Ready to scan";
      byId("trace-list").innerHTML = `
        <div class="trace-item"><span class="trace-step step-done"><svg viewBox="0 0 24 24"><path d="m5 12 4 4L19 6"/></svg></span><div><strong>Connected to finance database</strong><p>${connected ? "SQLite · finance.db" : "Demo data · sample invoices"}</p></div><time>now</time></div>
        <div class="trace-item"><span class="trace-step step-idle"><svg viewBox="0 0 24 24"><path d="M12 7v5l3 2"/></svg></span><div><strong>Waiting for your next scan</strong><p>Agent actions require your approval</p></div></div>`;
      render();
      toast(connected ? "Database reset and sample invoices restored." : "Demo dashboard restored to its starting state.");
    } catch (error) {
      toast(`Could not reset the backend database: ${error.message}`, true);
    }
  }

  function bindEvents() {
    byId("scan-button").addEventListener("click", runScan);
    byId("reset-button").addEventListener("click", resetDemo);
    byId("invoice-search").addEventListener("input", renderInvoices);
    byId("invoice-filter").addEventListener("change", renderInvoices);
    byId("view-all-invoices").addEventListener("click", () => {
      byId("invoice-filter").value = "all";
      byId("invoice-search").value = "";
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
