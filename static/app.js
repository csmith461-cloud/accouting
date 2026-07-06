/* Spend — frontend */
"use strict";

const $ = (sel) => document.querySelector(sel);
const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
const usd0 = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });
const fmt = (n) => usd.format(n);
const monthName = (ym) => {
  const [y, m] = ym.split("-").map(Number);
  return new Date(y, m - 1, 1).toLocaleDateString("en-US", { month: "short", year: "numeric" });
};

let BOOT = { accounts: [], categories: [], months: [], transaction_count: 0 };
const txnState = { offset: 0, limit: 100, total: 0 };

async function api(path, opts = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || res.statusText);
  return data;
}

/* ---------------- tabs ---------------- */
function showTab(name) {
  document.querySelectorAll("nav button").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.id === "tab-" + name));
  if (name === "dashboard") loadDashboard();
  if (name === "transactions") loadTransactions(true);
  if (name === "recurring") loadRecurring();
  if (name === "budgets") loadBudgets();
  if (name === "rules") loadRules();
}
$("#nav").addEventListener("click", (e) => {
  if (e.target.dataset.tab) showTab(e.target.dataset.tab);
});

/* ---------------- bootstrap ---------------- */
async function loadBootstrap() {
  BOOT = await api("/api/bootstrap");
  // month selects
  const dashSel = $("#dash-month");
  const cur = dashSel.value;
  dashSel.innerHTML = BOOT.months.map((m) => `<option value="${m}">${monthName(m)}</option>`).join("");
  if (cur && BOOT.months.includes(cur)) dashSel.value = cur;
  $("#txn-month").innerHTML =
    '<option value="">All months</option>' +
    BOOT.months.map((m) => `<option value="${m}">${monthName(m)}</option>`).join("");
  // categories
  const catOpts = BOOT.categories.map((c) => `<option value="${c}">${c}</option>`).join("");
  $("#txn-category").innerHTML = '<option value="">All categories</option>' + catOpts;
  $("#rule-category").innerHTML = catOpts;
  $("#budget-category").innerHTML = BOOT.categories
    .filter((c) => !["Income", "Transfers", "Credit Card Payment", "Uncategorized"].includes(c))
    .map((c) => `<option value="${c}">${c}</option>`).join("");
  // accounts
  $("#txn-account").innerHTML =
    '<option value="">All accounts</option>' +
    BOOT.accounts.map((a) => `<option value="${a.id}">${a.name}</option>`).join("");
  $("#account-names").innerHTML = BOOT.accounts.map((a) => `<option value="${a.name}">`).join("");
}

/* ---------------- tooltip ---------------- */
const tooltip = $("#tooltip");
function showTooltip(evt, html) {
  tooltip.innerHTML = html;
  tooltip.style.display = "block";
  const pad = 14;
  let x = evt.clientX + pad, y = evt.clientY + pad;
  const r = tooltip.getBoundingClientRect();
  if (x + r.width > window.innerWidth - 8) x = evt.clientX - r.width - pad;
  if (y + r.height > window.innerHeight - 8) y = evt.clientY - r.height - pad;
  tooltip.style.left = x + "px";
  tooltip.style.top = y + "px";
}
function hideTooltip() { tooltip.style.display = "none"; }

/* ---------------- dashboard ---------------- */
$("#dash-month").addEventListener("change", loadDashboard);

async function loadDashboard() {
  if (!BOOT.transaction_count) {
    $("#dash-empty").style.display = "";
    $("#dash-body").style.display = "none";
    return;
  }
  $("#dash-empty").style.display = "none";
  $("#dash-body").style.display = "";
  const month = $("#dash-month").value || "";
  const d = await api("/api/dashboard" + (month ? `?month=${month}` : ""));
  if (!month && d.month) $("#dash-month").value = d.month;

  // tiles
  const spendDelta = d.prev_spending ? d.spending - d.prev_spending : null;
  const deltaHtml = spendDelta === null ? "" :
    `<div class="delta ${spendDelta > 0 ? "up-bad" : "down-good"}">` +
    `${spendDelta > 0 ? "▲" : "▼"} ${fmt(Math.abs(spendDelta))} vs ${monthName(d.prev_month)}</div>`;
  $("#dash-tiles").innerHTML = `
    <div class="tile"><div class="label">Spending in ${monthName(d.month)}</div>
      <div class="value">${fmt(d.spending)}</div>${deltaHtml}</div>
    <div class="tile"><div class="label">Income</div>
      <div class="value">${fmt(d.income)}</div></div>
    <div class="tile"><div class="label">Net</div>
      <div class="value" style="color:${d.net >= 0 ? "var(--good)" : "var(--critical)"}">${fmt(d.net)}</div></div>
    <div class="tile"><div class="label">Recurring charges</div>
      <div class="value">${fmt(d.recurring_monthly)}<span style="font-size:13px;font-weight:400;color:var(--muted)">/mo</span></div>
      <div class="delta">${d.recurring_active_count} active — see Recurring tab</div></div>`;

  renderMonthlyChart(d.series, d.month);
  renderHBars($("#chart-categories"), d.categories, (c) => {
    $("#txn-month").value = d.month;
    $("#txn-category").value = c.category;
    $("#txn-search").value = "";
    showTab("transactions");
  }, "category");
  renderHBars($("#chart-merchants"), d.merchants, (m) => {
    $("#txn-month").value = d.month;
    $("#txn-category").value = "";
    $("#txn-search").value = m.merchant;
    showTab("transactions");
  }, "merchant");

  const bc = $("#dash-budgets-card");
  if (d.budgets.length) {
    bc.style.display = "";
    $("#dash-budgets").innerHTML = d.budgets.map(budgetMeter).join("");
  } else {
    bc.style.display = "none";
  }
}

function budgetMeter(b) {
  const pct = Math.min(100, (b.spent / b.monthly_limit) * 100);
  const over = b.spent > b.monthly_limit;
  return `<div class="meter-row">
    <div>${esc(b.category)}</div>
    <div class="meter ${over ? "over" : ""}"><div style="width:${pct}%"></div></div>
    <div class="nums">${fmt(b.spent)} of ${usd0.format(b.monthly_limit)}</div>
    <div class="flag">${over ? "⚠ over budget" : ""}</div>
  </div>`;
}

function renderHBars(el, items, onClick, key) {
  if (!items.length) { el.innerHTML = '<div class="empty">Nothing here for this month.</div>'; return; }
  const max = Math.max(...items.map((i) => i.amount));
  el.innerHTML = items.map((i, idx) => `
    <div class="hbar-row" data-i="${idx}" title="View transactions">
      <div class="name">${esc(i[key])}</div>
      <div class="bar-track"><div class="bar-fill" style="width:${(i.amount / max) * 100}%"></div></div>
      <div class="amt">${fmt(i.amount)}</div>
    </div>`).join("");
  el.querySelectorAll(".hbar-row").forEach((row) => {
    row.addEventListener("click", () => onClick(items[+row.dataset.i]));
    row.addEventListener("mousemove", (e) => {
      const it = items[+row.dataset.i];
      showTooltip(e, `<div class="t-title">${esc(it[key])}</div>
        <div class="t-row"><span>Total</span><b>${fmt(it.amount)}</b></div>
        <div class="t-row"><span>Transactions</span><b>${it.count}</b></div>`);
    });
    row.addEventListener("mouseleave", hideTooltip);
  });
}

/* Grouped bar chart: spending (series-1) vs income (series-2) per month. */
function renderMonthlyChart(series, activeMonth) {
  const el = $("#chart-monthly");
  if (!series.length) { el.innerHTML = '<div class="empty">No data yet.</div>'; return; }
  const W = Math.max(el.clientWidth || 560, 560, series.length * 76), H = 240;
  const M = { top: 14, right: 8, bottom: 26, left: 52 };
  const iw = W - M.left - M.right, ih = H - M.top - M.bottom;
  const maxVal = Math.max(1, ...series.map((s) => Math.max(s.spending, s.income)));
  const step = niceStep(maxVal / 4);
  const top = Math.ceil(maxVal / step) * step;
  const y = (v) => M.top + ih - (v / top) * ih;
  const band = iw / series.length;
  const barW = Math.min(24, (band - 18) / 2);

  let g = "";
  for (let v = 0; v <= top; v += step) {
    g += `<line x1="${M.left}" y1="${y(v)}" x2="${W - M.right}" y2="${y(v)}"
            stroke="var(--grid)" stroke-width="1"/>
          <text x="${M.left - 8}" y="${y(v) + 4}" text-anchor="end">${compact(v)}</text>`;
  }
  let bars = "";
  series.forEach((s, i) => {
    const cx = M.left + band * i + band / 2;
    const x1 = cx - barW - 1, x2 = cx + 1; // 2px surface gap between the pair
    bars += barPath(x1, y(s.spending), barW, y(0) - y(s.spending), "var(--series-1)", i, "spending");
    bars += barPath(x2, y(s.income), barW, y(0) - y(s.income), "var(--series-2)", i, "income");
    const lbl = s.month.slice(5) === "01" || i === 0
      ? monthName(s.month) : new Date(+s.month.slice(0, 4), +s.month.slice(5) - 1, 1)
          .toLocaleDateString("en-US", { month: "short" });
    bars += `<text x="${cx}" y="${H - 8}" text-anchor="middle"
              style="${s.month === activeMonth ? "font-weight:600;fill:var(--ink)" : ""}">${lbl}</text>`;
    bars += `<rect class="hit" data-i="${i}" x="${M.left + band * i}" y="${M.top}"
              width="${band}" height="${ih}" fill="transparent"/>`;
  });
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img"
      aria-label="Monthly income versus spending bar chart">
    ${g}
    <line x1="${M.left}" y1="${y(0)}" x2="${W - M.right}" y2="${y(0)}" stroke="var(--baseline)" stroke-width="1"/>
    ${bars}</svg>`;
  el.querySelectorAll(".hit").forEach((hit) => {
    hit.addEventListener("mousemove", (e) => {
      const s = series[+hit.dataset.i];
      showTooltip(e, `<div class="t-title">${monthName(s.month)}</div>
        <div class="t-row"><span>Spending</span><b>${fmt(s.spending)}</b></div>
        <div class="t-row"><span>Income</span><b>${fmt(s.income)}</b></div>
        <div class="t-row"><span>Net</span><b>${fmt(s.income - s.spending)}</b></div>`);
    });
    hit.addEventListener("mouseleave", hideTooltip);
    hit.addEventListener("click", () => {
      $("#dash-month").value = series[+hit.dataset.i].month;
      loadDashboard();
    });
  });
}

/* bar with 4px rounded top, square baseline */
function barPath(x, yTop, w, h, fill, i, kind) {
  if (h <= 0) return "";
  const r = Math.min(4, h, w / 2);
  return `<path d="M${x},${yTop + h} L${x},${yTop + r} Q${x},${yTop} ${x + r},${yTop}
    L${x + w - r},${yTop} Q${x + w},${yTop} ${x + w},${yTop + r} L${x + w},${yTop + h} Z"
    fill="${fill}"/>`;
}

function niceStep(raw) {
  const mag = Math.pow(10, Math.floor(Math.log10(Math.max(raw, 1))));
  for (const m of [1, 2, 2.5, 5, 10]) if (raw <= m * mag) return m * mag;
  return 10 * mag;
}
const compact = (v) => (v >= 1000 ? "$" + (v / 1000).toFixed(v % 1000 ? 1 : 0) + "K" : "$" + v);

/* ---------------- transactions ---------------- */
["txn-month", "txn-category", "txn-account"].forEach((id) =>
  $("#" + id).addEventListener("change", () => loadTransactions(true)));
let searchTimer;
$("#txn-search").addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => loadTransactions(true), 250);
});
$("#txn-more").addEventListener("click", () => loadTransactions(false));

async function loadTransactions(reset) {
  if (reset) txnState.offset = 0;
  const p = new URLSearchParams();
  if ($("#txn-month").value) p.set("month", $("#txn-month").value);
  if ($("#txn-category").value) p.set("category", $("#txn-category").value);
  if ($("#txn-account").value) p.set("account_id", $("#txn-account").value);
  if ($("#txn-search").value.trim()) p.set("q", $("#txn-search").value.trim());
  p.set("limit", txnState.limit);
  p.set("offset", txnState.offset);
  const d = await api("/api/transactions?" + p);
  txnState.total = d.total;
  const rows = d.transactions.map(txnRow).join("");
  const body = $("#txn-body");
  if (reset) body.innerHTML = rows || '<tr><td colspan="6"><div class="empty">No transactions match.</div></td></tr>';
  else body.insertAdjacentHTML("beforeend", rows);
  txnState.offset += d.transactions.length;
  $("#txn-count").textContent = `${txnState.offset} of ${d.total}`;
  $("#txn-more").style.display = txnState.offset < d.total ? "" : "none";
  bindTxnRows(body);
}

function txnRow(t) {
  const cls = t.amount < 0 ? "amount-neg" : "amount-pos";
  const opts = BOOT.categories.map((c) =>
    `<option value="${c}" ${c === t.category ? "selected" : ""}>${c}</option>`).join("");
  return `<tr data-id="${t.id}" data-merchant="${esc(t.merchant)}">
    <td style="white-space:nowrap">${t.date}</td>
    <td><span class="desc" title="${esc(t.description)}">${esc(t.description)}</span>
        ${t.notes ? `<span class="sub">📝 ${esc(t.notes)}</span>` : ""}</td>
    <td class="muted">${esc(t.account_name || "")}</td>
    <td><select class="cat">${opts}</select></td>
    <td class="num ${cls}">${t.amount < 0 ? fmt(t.amount) : "+" + fmt(t.amount)}</td>
    <td><button class="icon del" title="Delete transaction">✕</button></td>
  </tr>`;
}

function bindTxnRows(body) {
  body.querySelectorAll("tr:not([data-bound])").forEach((tr) => {
    tr.dataset.bound = "1";
    const id = tr.dataset.id;
    if (!id) return;
    tr.querySelector(".cat").addEventListener("change", async (e) => {
      const category = e.target.value;
      const merchant = tr.dataset.merchant;
      const always = merchant &&
        confirm(`Categorize as ${category}.\n\nAlso create a rule so "${merchant}" is ALWAYS ${category}?\n\nOK = yes, always · Cancel = just this one`);
      const res = await api("/api/transactions/" + id, {
        method: "PATCH",
        body: { category, create_rule: always, rule_pattern: merchant },
      });
      if (res.also_recategorized) loadTransactions(true);
    });
    tr.querySelector(".del").addEventListener("click", async () => {
      if (!confirm("Delete this transaction?")) return;
      await api("/api/transactions/" + id, { method: "DELETE" });
      tr.remove();
    });
  });
}

/* ---------------- recurring ---------------- */
const PERIOD_LABEL = { weekly: "wk", biweekly: "2 wks", monthly: "mo", quarterly: "qtr", yearly: "yr" };
async function loadRecurring() {
  const d = await api("/api/recurring");
  const active = d.recurring.filter((r) => r.active);
  const monthly = active.reduce((s, r) => s + r.monthly_cost, 0);
  $("#rec-tiles").innerHTML = `
    <div class="tile"><div class="label">Active recurring charges</div><div class="value">${active.length}</div></div>
    <div class="tile"><div class="label">Estimated monthly cost</div><div class="value">${fmt(monthly)}</div></div>
    <div class="tile"><div class="label">Estimated yearly cost</div><div class="value">${fmt(monthly * 12)}</div></div>`;
  if (!d.recurring.length) {
    $("#rec-grid").innerHTML = '<div class="empty">No recurring charges detected yet. Import a few months of statements so patterns can emerge.</div>';
    return;
  }
  $("#rec-grid").innerHTML = d.recurring.map((r) => `
    <div class="rec-card ${r.active ? "" : "inactive"}" data-merchant="${esc(r.merchant)}" style="cursor:pointer" title="View transactions">
      <div class="merchant">${esc(r.merchant)}</div>
      <div class="price">${fmt(r.typical_amount)} <span>/ ${PERIOD_LABEL[r.period] || r.period}</span></div>
      <div class="meta">${esc(r.category)} · ${r.count}× · ${fmt(r.monthly_cost)}/mo${r.variable ? " · varies" : ""}</div>
      <div class="meta">${r.active ? "Next ~" + r.next_expected : "Inactive — last seen " + r.last_date}</div>
    </div>`).join("");
  $("#rec-grid").querySelectorAll(".rec-card").forEach((card) =>
    card.addEventListener("click", () => {
      $("#txn-month").value = "";
      $("#txn-category").value = "";
      $("#txn-search").value = card.dataset.merchant;
      showTab("transactions");
    }));
}

/* ---------------- budgets ---------------- */
$("#budget-save").addEventListener("click", async () => {
  const category = $("#budget-category").value;
  const limit = parseFloat($("#budget-limit").value || "0");
  await api("/api/budgets", { method: "PUT", body: { category, monthly_limit: limit } });
  $("#budget-limit").value = "";
  loadBudgets();
});

async function loadBudgets() {
  const month = $("#dash-month").value || (BOOT.months[0] || "");
  const [b, d] = await Promise.all([
    api("/api/budgets"),
    BOOT.transaction_count ? api("/api/dashboard" + (month ? `?month=${month}` : "")) : null,
  ]);
  const spent = {};
  (d ? d.categories : []).forEach((c) => (spent[c.category] = c.amount));
  if (!b.budgets.length) {
    $("#budget-list").innerHTML = '<div class="empty">No budgets set yet.</div>';
    return;
  }
  $("#budget-list").innerHTML = b.budgets
    .map((x) => budgetMeter({ ...x, spent: spent[x.category] || 0 }))
    .join("");
}

/* ---------------- rules ---------------- */
$("#rule-add").addEventListener("click", async () => {
  const pattern = $("#rule-pattern").value.trim();
  if (!pattern) return;
  await api("/api/rules", { method: "POST", body: { pattern, category: $("#rule-category").value } });
  $("#rule-pattern").value = "";
  loadRules();
});
$("#rules-apply-uncat").addEventListener("click", () => applyRules(true));
$("#rules-apply-all").addEventListener("click", () => applyRules(false));

async function applyRules(onlyUncat) {
  if (!onlyUncat && !confirm("Re-categorize ALL transactions from rules? Manual category edits without a rule will be overwritten.")) return;
  const r = await api("/api/rules/apply", { method: "POST", body: { only_uncategorized: onlyUncat } });
  $("#rules-notice").innerHTML = `<div class="notice success">Re-categorized ${r.recategorized} of ${r.scanned} transactions scanned.</div>`;
}

async function loadRules() {
  const d = await api("/api/rules");
  $("#rules-body").innerHTML = d.rules.length
    ? d.rules.map((r) => `<tr>
        <td><code>${esc(r.pattern)}</code></td><td>${esc(r.category)}</td>
        <td><button class="icon" data-id="${r.id}" title="Delete rule">✕</button></td></tr>`).join("")
    : '<tr><td colspan="3"><div class="empty">No custom rules yet. They also get created when you pick "always" while editing a transaction\'s category.</div></td></tr>';
  $("#rules-body").querySelectorAll("button").forEach((b) =>
    b.addEventListener("click", async () => {
      await api("/api/rules/" + b.dataset.id, { method: "DELETE" });
      loadRules();
    }));
}

/* ---------------- import ---------------- */
const dropzone = $("#dropzone");
const fileInput = $("#file-input");
dropzone.addEventListener("click", () => fileInput.click());
dropzone.addEventListener("dragover", (e) => { e.preventDefault(); dropzone.classList.add("drag"); });
dropzone.addEventListener("dragleave", () => dropzone.classList.remove("drag"));
dropzone.addEventListener("drop", (e) => {
  e.preventDefault();
  dropzone.classList.remove("drag");
  handleFiles(e.dataTransfer.files);
});
fileInput.addEventListener("change", () => handleFiles(fileInput.files));

let fileQueue = [];
function handleFiles(list) {
  fileQueue = [...list];
  $("#import-result").innerHTML = "";
  nextFile();
}

async function nextFile() {
  $("#import-preview").innerHTML = "";
  const file = fileQueue.shift();
  if (!file) return;
  const content = await file.text();
  let prev;
  try {
    prev = await api("/api/preview", { method: "POST", body: { filename: file.name, content } });
  } catch (e) {
    addResult(`<div class="notice error">${esc(file.name)}: ${esc(e.message)}</div>`);
    return nextFile();
  }
  renderPreview(file, content, prev);
}

function renderPreview(file, content, prev) {
  const el = $("#import-preview");
  const detected = prev.detected
    ? `<span class="pill ok">✓ ${esc(prev.detected)}</span>`
    : `<span class="pill">Unknown format — map the columns below</span>`;
  let html = `<div class="notice"><b>${esc(file.name)}</b> &nbsp;${detected}</div>`;

  if (prev.needs_mapping) {
    const cols = prev.columns.length
      ? prev.columns.map((c, i) => ({ value: c, label: c }))
      : (prev.raw_sample[0] || []).map((_, i) => ({ value: i, label: `Column ${i + 1}` }));
    const optHtml = (extra) =>
      (extra ? '<option value="">—</option>' : "") +
      cols.map((c) => `<option value="${esc(String(c.value))}">${esc(c.label)}</option>`).join("");
    html += `
      <div class="map-grid">
        <label>Date column</label><select id="map-date">${optHtml(false)}</select>
        <label>Description column</label><select id="map-desc">${optHtml(false)}</select>
        <label>Amount column</label><select id="map-amount">${optHtml(true)}</select>
        <label>…or Debit column</label><select id="map-debit">${optHtml(true)}</select>
        <label>and Credit column</label><select id="map-credit">${optHtml(true)}</select>
      </div>
      <label style="display:block;margin:8px 0"><input type="checkbox" id="map-flip">
        Charges are <b>positive</b> numbers in this file (common for credit cards) — flip the signs</label>`;
    if (prev.raw_sample.length) {
      html += `<div class="table-scroll"><table><tbody>` +
        prev.raw_sample.map((r) => `<tr>${r.map((c) => `<td>${esc(c)}</td>`).join("")}</tr>`).join("") +
        `</tbody></table></div>`;
    }
  } else if (prev.sample && prev.sample.length) {
    html += `<div class="table-scroll"><table>
      <thead><tr><th>Date</th><th>Description</th><th class="num">Amount</th></tr></thead><tbody>` +
      prev.sample.map((t) => `<tr><td>${t.date}</td><td>${esc(t.description)}</td>
        <td class="num ${t.amount < 0 ? "amount-neg" : "amount-pos"}">${fmt(t.amount)}</td></tr>`).join("") +
      `</tbody></table></div>
      <p class="muted" style="font-size:12px">Preview of the first rows — spending should show negative, income positive.
      If the signs look backwards:
      <label><input type="checkbox" id="map-flip"> flip signs on import</label></p>`;
  }
  if (prev.errors && prev.errors.length) {
    html += `<div class="notice error">Some rows could not be parsed:<br>${prev.errors.map(esc).join("<br>")}</div>`;
  }
  html += `<div class="toolbar" style="margin-top:12px">
    <button class="btn" id="do-import">Import ${esc(file.name)}</button>
    <button class="btn secondary" id="skip-import">Skip this file</button>
  </div>`;
  el.innerHTML = html;

  $("#skip-import").addEventListener("click", nextFile);
  $("#do-import").addEventListener("click", async () => {
    const btn = $("#do-import");
    btn.disabled = true;
    const body = {
      filename: file.name,
      content,
      account: $("#import-account").value.trim() || file.name.replace(/\.[^.]+$/, ""),
      account_type: $("#import-account-type").value,
      flip_signs: !!($("#map-flip") && $("#map-flip").checked),
    };
    if (prev.needs_mapping) {
      const val = (id) => {
        const v = $(id).value;
        if (v === "") return null;
        return prev.columns.length ? v : parseInt(v, 10);
      };
      body.mapping = {
        date: val("#map-date"), desc: val("#map-desc"), amount: val("#map-amount"),
        debit: val("#map-debit"), credit: val("#map-credit"),
      };
      if (body.mapping.amount === null && body.mapping.debit === null && body.mapping.credit === null) {
        alert("Pick an Amount column, or a Debit and/or Credit column.");
        btn.disabled = false;
        return;
      }
    }
    try {
      const r = await api("/api/import", { method: "POST", body });
      addResult(`<div class="notice success"><b>${esc(file.name)}</b> → account “${esc(r.account)}”:
        imported ${r.imported} transaction${r.imported === 1 ? "" : "s"}, skipped ${r.duplicates} duplicate${r.duplicates === 1 ? "" : "s"}.
        ${r.errors.length ? `<br>Rows with problems: ${r.errors.map(esc).join("; ")}` : ""}</div>`);
      await loadBootstrap();
    } catch (e) {
      addResult(`<div class="notice error">${esc(file.name)}: ${esc(e.message)}</div>`);
    }
    nextFile();
  });
}

function addResult(html) { $("#import-result").insertAdjacentHTML("beforeend", html); }

/* ---------------- utils ---------------- */
function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

/* ---------------- init ---------------- */
(async function init() {
  await loadBootstrap();
  loadDashboard();
})();
