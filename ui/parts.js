// ---------- components and lists: what the form repeats, as Visualizer components (userwidgets) or segments ----------
// Loaded after app.js (uses $, el, api, toast, after, render, state, showTab). Server side: parts.py, /api/parts*.
let partsData = null, partsBusy = false;

async function loadParts() {
  try { partsData = await api("/api/parts"); } catch (e) { partsData = { ok: false, say: e.message }; }
  partsBadge();
  return partsData;
}

// the tab says how many suggestions wait, so a finished build points at it
function partsBadge() {
  const tab = document.querySelector('[data-tab="parts"]');
  if (!tab) return;
  const n = partsData && partsData.ok ? partsData.groups.length + partsData.matches.length : 0;
  tab.textContent = "Components";
  if (n) { const b = el("span", "news", String(n)); b.title = `${n} suggestion${n > 1 ? "s" : ""}`; tab.append(b); }
}

function pickWidget(id) {
  return api("/api/select", { id }).then((s) => { state = s; render(); });
}

function idChips(ids) {
  const box = el("div", "parts-ids");
  for (const id of ids) {
    const b = el("button", "chip", id);
    b.type = "button";
    b.title = "Select it in the canvas";
    b.addEventListener("click", () => pickWidget(id));
    box.append(b);
  }
  return box;
}

async function partsAction(path, body, label) {
  if (partsBusy) return;
  partsBusy = true;
  drawParts();
  toast("Working… (measuring the panels at every breakpoint)");
  try {
    const res = await api(path, body);
    toast(res.say || "");
    if (res.ok !== false && res.form) after(res, label, "panel");
    else $("heard").textContent = res.say || "";
  } catch (e) {
    toast(e.message);
  } finally {
    partsBusy = false;
    await loadParts();
    drawParts();
  }
}

function nameInput(value) {
  const i = el("input", "parts-name");
  i.value = value;
  i.spellcheck = false;
  i.setAttribute("aria-label", "Name");
  i.title = "3 to 40 letters and digits, starting with a letter";
  return i;
}

function drawParts() {
  const box = $("parts");
  if (!box) return;
  box.replaceChildren();
  const head = el("div", "parts-head");
  const again = el("button", "ghost", partsBusy ? "Working…" : "Look again");
  again.disabled = partsBusy;
  again.addEventListener("click", async () => { await loadParts(); drawParts(); });
  head.append(el("div", "flow-title", "Components and lists"), again);
  box.append(head);
  box.append(el("p", "muted small", "Panels the form repeats can become one Visualizer component (each copy keeps its own words and pictures), " +
    "or a segment when they are rows one under another. Made here, they go into the project when you save."));
  const d = partsData;
  if (!d) { box.append(el("p", "muted small", "Looking…")); return; }
  if (!d.ok) { box.append(el("p", "muted small", d.say || "Could not look at the form.")); return; }

  // 1. repeated in this form
  box.append(el("h3", "parts-h", "Repeated in this form"));
  if (!d.groups.length) box.append(el("p", "muted small", "Nothing repeats yet: two or more panels with the same widgets, skins and sizes."));
  for (const g of d.groups) {
    const card = el("div", "parts-card");
    card.append(el("div", "parts-title", `${g.count} panels built the same way`));
    card.append(el("div", "muted small", `${g.widgets} widgets each · ${g.words.filter(Boolean).slice(0, 4).join(" · ")}`));
    card.append(idChips(g.ids));
    const like = d.matches.find((m) => g.ids.every((id) => m.ids.includes(id)));
    const row = el("div", "parts-row");
    const name = nameInput(like ? like.short : g.name);
    row.append(name);
    if (like) {
      const use = el("button", "primary", `Use ${like.short}`);
      use.title = `${like.short} already exists (${like.where === "saywright" ? "made in Saywright" : "in the project"}): put it in all ${g.count} places`;
      use.disabled = partsBusy;
      use.addEventListener("click", () => partsAction("/api/parts/use", { folder: like.component, ids: g.ids }, `use component ${like.short}`));
      row.append(use);
    }
    const make = el("button", like ? "" : "primary", "Make component");
    make.disabled = partsBusy;
    make.addEventListener("click", () => partsAction("/api/parts/component", { name: name.value.trim(), ids: g.ids }, `make component ${name.value.trim()}`));
    row.append(make);
    if (g.list) {
      const seg = el("button", "", "Make a list");
      seg.title = "One Segment with a row template and one data row per panel (they are rows one under another)";
      seg.disabled = partsBusy;
      seg.addEventListener("click", () => partsAction("/api/parts/segment", { name: name.value.trim(), ids: g.ids }, `make segment ${name.value.trim()}`));
      row.append(seg);
    }
    card.append(row);
    box.append(card);
  }

  // 2. look-alikes of components that exist, not already shown with a group
  const loose = d.matches.filter((m) => !d.groups.some((g) => g.ids.every((id) => m.ids.includes(id))));
  if (loose.length) {
    box.append(el("h3", "parts-h", "Looks like a component you have"));
    for (const m of loose) {
      const card = el("div", "parts-card");
      card.append(el("div", "parts-title", `${m.ids.length} panel${m.ids.length > 1 ? "s" : ""} built like ${m.short}`));
      card.append(idChips(m.ids));
      const use = el("button", "primary", `Use ${m.short}`);
      use.disabled = partsBusy;
      use.addEventListener("click", () => partsAction("/api/parts/use", { folder: m.component, ids: m.ids }, `use component ${m.short}`));
      const row = el("div", "parts-row");
      row.append(use);
      card.append(row);
      box.append(card);
    }
  }

  // 3. the selected panel on its own
  const sel = state && state.selected;
  const selNode = sel && partsFindNode(state.tree, sel);
  if (selNode && (selNode.type === "flex" || selNode.type === "scrollflex") && selNode.children && selNode.children.length) {
    box.append(el("h3", "parts-h", "Selected panel"));
    const card = el("div", "parts-card");
    card.append(el("div", "parts-title", sel));
    const row = el("div", "parts-row");
    const name = nameInput(sel.replace(/^flx/, "").replace(/\d+$/, "") || "Panel");
    const make = el("button", "", "Make it a component");
    make.disabled = partsBusy;
    make.addEventListener("click", () => partsAction("/api/parts/component", { name: name.value.trim(), ids: [sel] }, `make component ${name.value.trim()}`));
    row.append(name, make);
    card.append(row);
    box.append(card);
  }

  // 4. what the project has
  box.append(el("h3", "parts-h", `Components in ${status ? status.project_name : "this project"}`));
  const list = el("ul", "parts-list");
  for (const c of d.components) {
    const li = el("li");
    const left = el("div");
    left.append(el("b", "", c.name), el("span", "muted small", ` ${c.widgets} widgets${c.uses ? ` · ${c.uses} in this form` : ""}${c.from ? ` · from ${c.from}` : ""}`));
    li.append(left, el("span", c.where === "saywright" ? "badge" : "badge plain", c.where === "saywright" ? "Saywright" : "Visualizer"));
    const add = el("button", "ghost", "Add");
    add.title = "Put one in the selected panel";
    add.disabled = partsBusy;
    add.addEventListener("click", () => partsAction("/api/parts/insert", { folder: c.folder }, `add component ${c.name}`));
    li.append(add);
    list.append(li);
  }
  if (!d.components.length) list.append(el("li", "muted small", "No components yet."));
  box.append(list);

  box.append(el("h3", "parts-h", "Row templates (segments)"));
  const tl = el("ul", "parts-list");
  for (const t of d.segments) {
    const li = el("li");
    const left = el("div");
    left.append(el("b", "", t.file), el("span", "muted small", ` row ${t.row}${t.uses ? ` · ${t.uses} in this form` : ""}${t.from ? ` · from ${t.from}` : ""}`));
    li.append(left, el("span", t.where === "saywright" ? "badge" : "badge plain", t.where === "saywright" ? "Saywright" : "Visualizer"));
    tl.append(li);
  }
  if (!d.segments.length) tl.append(el("li", "muted small", "No row templates yet."));
  box.append(tl);
  box.append(el("p", "muted small", "Say or type: “make this a component called ProductCard”, “turn flxRowSavings into a list called Accounts”, “add the ProductCard component”."));
}

function partsFindNode(n, id) {
  if (!n) return null;
  if (n.id === id) return n;
  for (const c of n.children || []) { const f = partsFindNode(c, id); if (f) return f; }
  return null;
}

document.querySelector('[data-tab="parts"]').addEventListener("click", async () => { drawParts(); await loadParts(); drawParts(); });
