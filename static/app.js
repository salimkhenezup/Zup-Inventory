/* global fetch, document */

const api = {
  async req(path, opts = {}) {
    const res = await fetch(path, {
      headers: { "Content-Type": "application/json" },
      ...opts,
    });
    if (!res.ok) {
      let detail = `HTTP ${res.status}`;
      try {
        const data = await res.json();
        if (data && data.detail) detail = data.detail;
      } catch (_e) {
        /* ignore */
      }
      throw new Error(detail);
    }
    if (res.status === 204) return null;
    return res.json();
  },
  listComics: (belowThreshold = false) =>
    api.req(`/api/comics${belowThreshold ? "?below_threshold=true" : ""}`),
  createComic: (payload) =>
    api.req("/api/comics", { method: "POST", body: JSON.stringify(payload) }),
  updateComic: (id, payload) =>
    api.req(`/api/comics/${id}`, { method: "PATCH", body: JSON.stringify(payload) }),
  adjustComic: (id, delta) =>
    api.req(`/api/comics/${id}/adjust`, {
      method: "POST",
      body: JSON.stringify({ delta }),
    }),
  deleteComic: (id) => api.req(`/api/comics/${id}`, { method: "DELETE" }),
  recordSale: (id, payload) =>
    api.req(`/api/comics/${id}/sales`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listAlerts: (includeAck = false) =>
    api.req(`/api/alerts${includeAck ? "?include_acknowledged=true" : ""}`),
  ackAlert: (id) => api.req(`/api/alerts/${id}/acknowledge`, { method: "POST" }),
  inventoryValue: () => api.req("/api/reports/inventory-value"),
  topSellers: (limit = 10) => api.req(`/api/reports/top-sellers?limit=${limit}`),
};

const fmtMoney = (n) =>
  `$${Number(n).toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;

function toast(message, type = "info") {
  const el = document.getElementById("toast");
  el.textContent = message;
  el.className = `toast ${type}`;
  el.classList.remove("hidden");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => el.classList.add("hidden"), 2800);
}

function switchTab(name) {
  document.querySelectorAll(".tab-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.tab === name);
  });
  document.querySelectorAll(".tab-panel").forEach((p) => {
    p.classList.toggle("active", p.id === `tab-${name}`);
  });
  if (name === "inventory") loadInventory();
  if (name === "low-stock") loadLowStock();
  if (name === "reports") loadReports();
  if (name === "alerts") loadAlerts();
}

async function loadInventory() {
  try {
    const comics = await api.listComics();
    const tbody = document.querySelector("#inventory-table tbody");
    tbody.innerHTML = "";
    if (comics.length === 0) {
      tbody.innerHTML = `<tr><td colspan="8" class="muted">No comics yet. Click "Add Comic" to get started.</td></tr>`;
      return;
    }
    for (const c of comics) {
      const tr = document.createElement("tr");
      if (c.below_threshold) tr.classList.add("low-stock");
      tr.innerHTML = `
        <td>${escapeHtml(c.title)}</td>
        <td>#${escapeHtml(c.issue_number)}</td>
        <td>${c.quantity}</td>
        <td>${c.reorder_threshold}</td>
        <td>${fmtMoney(c.unit_price)}</td>
        <td>${fmtMoney(c.quantity * c.unit_price)}</td>
        <td><span class="pill ${c.below_threshold ? "low" : "ok"}">${
        c.below_threshold ? "Reorder" : "OK"
      }</span></td>
        <td class="row-actions">
          <button data-action="adjust" data-id="${c.id}" data-delta="1">+1</button>
          <button data-action="adjust" data-id="${c.id}" data-delta="-1">-1</button>
          <button data-action="sale" data-id="${c.id}" data-title="${escapeHtml(
        c.title
      )}" data-issue="${escapeHtml(c.issue_number)}">Sale</button>
          <button data-action="edit" data-id="${c.id}">Edit</button>
          <button data-action="delete" data-id="${c.id}" class="danger">Delete</button>
        </td>`;
      tbody.appendChild(tr);
    }
  } catch (e) {
    toast(e.message, "error");
  }
}

async function loadLowStock() {
  try {
    const comics = await api.listComics(true);
    const tbody = document.querySelector("#low-stock-table tbody");
    tbody.innerHTML = "";
    if (comics.length === 0) {
      tbody.innerHTML = `<tr><td colspan="5" class="muted">No items currently below the reorder threshold.</td></tr>`;
      return;
    }
    for (const c of comics) {
      const tr = document.createElement("tr");
      tr.classList.add("low-stock");
      tr.innerHTML = `
        <td>${escapeHtml(c.title)}</td>
        <td>#${escapeHtml(c.issue_number)}</td>
        <td>${c.quantity}</td>
        <td>${c.reorder_threshold}</td>
        <td>${fmtMoney(c.unit_price)}</td>`;
      tbody.appendChild(tr);
    }
  } catch (e) {
    toast(e.message, "error");
  }
}

async function loadReports() {
  try {
    const [value, top] = await Promise.all([api.inventoryValue(), api.topSellers()]);
    document.getElementById("report-total-value").textContent = fmtMoney(value.total_value);
    document.getElementById("report-total-units").textContent = value.total_units;
    document.getElementById("report-distinct-titles").textContent = value.distinct_titles;
    const tbody = document.querySelector("#top-sellers-table tbody");
    tbody.innerHTML = "";
    if (top.items.length === 0) {
      tbody.innerHTML = `<tr><td colspan="4" class="muted">No sales recorded yet.</td></tr>`;
      return;
    }
    for (const row of top.items) {
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td>${escapeHtml(row.title)}</td>
        <td>#${escapeHtml(row.issue_number)}</td>
        <td>${row.total_sold}</td>
        <td>${fmtMoney(row.revenue)}</td>`;
      tbody.appendChild(tr);
    }
  } catch (e) {
    toast(e.message, "error");
  }
}

async function loadAlerts() {
  try {
    const alerts = await api.listAlerts(true);
    const list = document.getElementById("alerts-list");
    list.innerHTML = "";
    const unackCount = alerts.filter((a) => !a.acknowledged).length;
    updateAlertBadge(unackCount);
    if (alerts.length === 0) {
      list.innerHTML = `<li class="muted">No alerts. You're all stocked up!</li>`;
      return;
    }
    for (const a of alerts) {
      const li = document.createElement("li");
      if (a.acknowledged) li.classList.add("acknowledged");
      const when = new Date(a.created_at + (a.created_at.endsWith("Z") ? "" : "Z"));
      li.innerHTML = `
        <div>
          <div>${escapeHtml(a.message)}</div>
          <small class="muted">${when.toLocaleString()}</small>
        </div>
        ${
          a.acknowledged
            ? `<span class="pill ok">Acknowledged</span>`
            : `<button data-action="ack-alert" data-id="${a.id}">Acknowledge</button>`
        }`;
      list.appendChild(li);
    }
  } catch (e) {
    toast(e.message, "error");
  }
}

async function refreshAlertBadge() {
  try {
    const alerts = await api.listAlerts(false);
    updateAlertBadge(alerts.length);
  } catch (_e) {
    /* ignore */
  }
}

function updateAlertBadge(count) {
  const badge = document.getElementById("alert-badge");
  badge.textContent = String(count);
  badge.classList.toggle("hidden", count === 0);
}

function openCreateModal() {
  document.getElementById("modal-title").textContent = "Add Comic";
  document.getElementById("comic-id").value = "";
  document.getElementById("comic-form").reset();
  document.getElementById("modal-backdrop").classList.remove("hidden");
}

function openEditModal(comic) {
  document.getElementById("modal-title").textContent = "Edit Comic";
  document.getElementById("comic-id").value = comic.id;
  document.getElementById("comic-title").value = comic.title;
  document.getElementById("comic-issue").value = comic.issue_number;
  document.getElementById("comic-quantity").value = comic.quantity;
  document.getElementById("comic-threshold").value = comic.reorder_threshold;
  document.getElementById("comic-price").value = comic.unit_price;
  document.getElementById("modal-backdrop").classList.remove("hidden");
}

function closeModal() {
  document.getElementById("modal-backdrop").classList.add("hidden");
}

function openSaleModal(id, title, issue) {
  document.getElementById("sale-comic-id").value = id;
  document.getElementById("sale-comic-label").textContent = `${title} #${issue}`;
  document.getElementById("sale-form").reset();
  document.getElementById("sale-quantity").value = 1;
  document.getElementById("sale-backdrop").classList.remove("hidden");
}

function closeSaleModal() {
  document.getElementById("sale-backdrop").classList.add("hidden");
}

async function handleComicFormSubmit(e) {
  e.preventDefault();
  const id = document.getElementById("comic-id").value;
  const payload = {
    title: document.getElementById("comic-title").value.trim(),
    issue_number: document.getElementById("comic-issue").value.trim(),
    quantity: Number(document.getElementById("comic-quantity").value),
    reorder_threshold: Number(document.getElementById("comic-threshold").value),
    unit_price: Number(document.getElementById("comic-price").value),
  };
  try {
    if (id) {
      await api.updateComic(Number(id), payload);
      toast("Comic updated", "success");
    } else {
      await api.createComic(payload);
      toast("Comic added", "success");
    }
    closeModal();
    await loadInventory();
    await refreshAlertBadge();
  } catch (e) {
    toast(e.message, "error");
  }
}

async function handleSaleSubmit(e) {
  e.preventDefault();
  const id = Number(document.getElementById("sale-comic-id").value);
  const quantity = Number(document.getElementById("sale-quantity").value);
  const priceRaw = document.getElementById("sale-price").value;
  const payload = { quantity_sold: quantity };
  if (priceRaw !== "") payload.unit_price = Number(priceRaw);
  try {
    await api.recordSale(id, payload);
    toast("Sale recorded", "success");
    closeSaleModal();
    await loadInventory();
    await refreshAlertBadge();
  } catch (e) {
    toast(e.message, "error");
  }
}

async function handleTableClick(e) {
  const btn = e.target.closest("button[data-action]");
  if (!btn) return;
  const id = Number(btn.dataset.id);
  const action = btn.dataset.action;
  try {
    if (action === "adjust") {
      await api.adjustComic(id, Number(btn.dataset.delta));
      await loadInventory();
      await refreshAlertBadge();
    } else if (action === "delete") {
      if (!confirm("Delete this comic and its sales history?")) return;
      await api.deleteComic(id);
      toast("Comic deleted", "success");
      await loadInventory();
      await refreshAlertBadge();
    } else if (action === "edit") {
      const comics = await api.listComics();
      const comic = comics.find((c) => c.id === id);
      if (comic) openEditModal(comic);
    } else if (action === "sale") {
      openSaleModal(id, btn.dataset.title, btn.dataset.issue);
    } else if (action === "ack-alert") {
      await api.ackAlert(id);
      await loadAlerts();
    }
  } catch (err) {
    toast(err.message, "error");
  }
}

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  }[c]));
}

document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll(".tab-btn").forEach((b) => {
    b.addEventListener("click", () => switchTab(b.dataset.tab));
  });
  document.getElementById("open-add-modal").addEventListener("click", openCreateModal);
  document.getElementById("cancel-modal").addEventListener("click", closeModal);
  document.getElementById("cancel-sale").addEventListener("click", closeSaleModal);
  document.getElementById("comic-form").addEventListener("submit", handleComicFormSubmit);
  document.getElementById("sale-form").addEventListener("submit", handleSaleSubmit);
  document.addEventListener("click", handleTableClick);

  loadInventory();
  refreshAlertBadge();
  setInterval(refreshAlertBadge, 30000);
});
