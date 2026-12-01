// ---------- workspaces and projects: pick a workspace, pick a project, then work on its forms in the canvas ----------
// Loaded after app.js and uses its helpers ($, el, api, toast, render, refreshStatus, state).
let homeData = null, homeWs = null, homeProject = null;

function updateCrumb() {
  if (!status) return;
  $("crumbWs").textContent = status.workspace || "Workspace";
  $("crumbProject").textContent = status.project_name || "Project";
  $("btnHome").title = `Workspace ${status.workspace} / project ${status.project_name}: click for all workspaces and projects`;
}

async function openHome(projectPath = null) {
  homeData = await api("/api/workspaces");
  const ws = homeData.workspaces;
  if (!homeWs || !ws.some((w) => w.path === homeWs)) {
    homeWs = (ws.find((w) => w.projects.some((p) => p.current)) || ws[0]).path;
  }
  $("home").hidden = false;
  drawWorkspaces();
  if (projectPath) showProject(projectPath); else showProjects();
}
function closeHome() { $("home").hidden = true; }

function drawWorkspaces() {
  const list = $("wsList");
  list.replaceChildren();
  for (const w of homeData.workspaces) {
    const li = el("li", (w.path === homeWs ? "on" : "") + (w.exists ? "" : " missing"));
    li.append(el("span", "ws-name", w.name), el("span", "ws-count", w.exists ? `${w.projects.length}` : "missing"), el("span", "ws-path", w.path));
    li.title = w.path;
    if (!w.projects.some((p) => p.current)) {
      const x = el("button", "ws-remove", "✕");
      x.title = "Take this workspace off the list (nothing on disk is touched)";
      x.addEventListener("click", async (e) => {
        e.stopPropagation();
        const r = await api("/api/workspaces/remove", { path: w.path });
        toast(r.say);
        if (r.ok) { homeData = r; if (homeWs === w.path) homeWs = null; openHome(); }
      });
      li.append(x);
    }
    li.addEventListener("click", () => { homeWs = w.path; drawWorkspaces(); showProjects(); });
    list.append(li);
  }
}

function currentWs() { return homeData.workspaces.find((w) => w.path === homeWs) || homeData.workspaces[0]; }

function showProjects() {
  homeProject = null;
  const w = currentWs();
  $("homeProject").hidden = true;
  $("homeProjects").hidden = false;
  $("homeWsName").textContent = w.name;
  $("homeWsPath").textContent = w.path;
  const grid = $("projGrid");
  grid.replaceChildren();
  for (const p of w.projects) {
    const card = el("button", "proj-card" + (p.current ? " current" : ""));
    const top = el("div", "pc-top");
    const name = el("div");
    name.append(el("div", "pc-name", p.name), el("div", "pc-sub", [p.modified && `Changed ${p.modified}`, p.viz_version && `Visualizer ${p.viz_version}`].filter(Boolean).join(" · ")));
    top.append(el("div", "pc-mark", p.name.slice(0, 1).toUpperCase()), name);
    if (p.current) top.append(el("span", "badge", "Open"));
    const stats = el("div", "pc-stats");
    for (const [n, label] of [[p.forms, "forms"], [p.components, "components"], [p.skins, "skins"]]) {
      const d = el("div"); d.append(el("b", "", String(n)), el("span", "", label)); stats.append(d);
    }
    const sub = el("div", "pc-sub", p.saywright_forms ? `${p.saywright_forms} made in Saywright` : "No Saywright forms yet");
    if (p.base) sub.textContent += ` · started from ${p.base}`;
    card.append(top, stats, sub);
    card.addEventListener("click", () => showProject(p.path));
    grid.append(card);
  }
  const add = el("button", "proj-card proj-new");
  add.append(el("b", "", "+"), el("span", "", "New project"));
  add.addEventListener("click", () => newProjectDialog());
  grid.append(add);
  if (!w.exists) grid.prepend(el("p", "proj-empty", "This folder is missing. Take it off the list, or add it again."));
}

async function showProject(path) {
  const r = await api(`/api/projects/forms?path=${encodeURIComponent(path)}`);
  if (!r.ok) { toast(r.say); return; }
  homeProject = r.project;
  const p = r.project;
  $("homeProjects").hidden = true;
  $("homeProject").hidden = false;
  $("backWsName").textContent = currentWs().name;
  $("projName").textContent = p.name;
  $("projMeta").textContent = p.path;
  $("btnOpenProject").textContent = p.current ? "Back to the canvas" : "Open in canvas";
  const facts = $("projFacts");
  facts.replaceChildren();
  for (const [n, label] of [[p.forms, "forms"], [p.saywright_forms, "made in Saywright"], [p.components, "components"], [p.skins, "skins"]]) {
    const d = el("div"); d.append(el("b", "", String(n)), el("span", "small muted", label)); facts.append(d);
  }
  if (p.base) facts.append(el("div", "small muted", `Started from ${p.base}`));
  const grid = $("formGrid");
  grid.replaceChildren();
  const forms = [...r.forms];
  if (r.unsaved) forms.unshift({ id: r.unsaved.id, saywright: true, widgets: r.unsaved.widgets, modified: "not saved yet", open: true, unsaved: true });
  for (const f of forms) {
    const card = el("div", "form-card" + (f.open ? " open" : ""));
    const meta = el("div", "fc-meta");
    meta.append(el("span", f.saywright ? "badge" : "badge plain", f.saywright ? "Saywright" : "Visualizer"));
    meta.append(el("span", "", `${f.widgets} widgets`), el("span", "", f.modified));
    if (f.open) meta.append(el("span", "badge", "In the canvas"));
    const acts = el("div", "fc-actions");
    if (f.saywright) {
      const b = el("button", "primary", f.open ? "Go to it" : "Open in canvas");
      b.addEventListener("click", () => enterProject(p.path, f.id));
      acts.append(b);
    }
    if (!f.unsaved) {
      const v = el("button", "ghost", "Preview");
      v.title = f.saywright ? "See it as it is saved" : "Made in Visualizer: Saywright shows it but does not edit it";
      v.addEventListener("click", () => previewForm(p.path, f.id));
      acts.append(v);
    }
    card.append(el("div", "fc-id", f.id), meta, acts);
    grid.append(card);
  }
  if (!forms.length) grid.append(el("p", "proj-empty", "No forms yet. Open it in the canvas and build one: say it, type it, or give it a Figma link."));
}

// open a project (and one of its Saywright forms) and go to the canvas
async function enterProject(path, form = null) {
  const same = homeProject && homeProject.current && (!form || (state && state.form === form));
  if (same) { closeHome(); return; }
  $("btnOpenProject").disabled = true;
  toast(`Opening ${path.split(/[\\/]/).pop()}…`);
  try {
    const r = await api("/api/projects/open", { path, form });
    toast(r.say);
    if (!r.ok) return;
    await afterProjectChange(r.state);
    closeHome();
  } finally {
    $("btnOpenProject").disabled = false;
  }
}

async function afterProjectChange(newState) {
  await refreshStatus();
  updateCrumb();
  meta = await api("/api/props-meta");
  propsFor = null;
  state = newState || await api("/api/state");
  shownVersion = -1;
  render();
  checkCompare(true);
}

async function previewForm(path, form) {
  const dlg = $("previewDlg");
  $("previewTitle").textContent = form;
  $("previewFrame").src = "about:blank";
  dlg.showModal();
  const r = await api("/api/projects/preview", { path, form });
  if (!r.ok) { dlg.close(); toast(r.say); return; }
  const box = dlg.querySelector(".preview-box"), frame = $("previewFrame");
  const s = Math.min(1, (box.clientWidth - 2) / 1366);
  frame.style.transform = `scale(${s})`;
  frame.src = r.url;
}
$("previewClose").addEventListener("click", () => $("previewDlg").close());

function newProjectDialog() {
  const dlg = $("projDlg"), ws = $("projWsIn"), base = $("projBaseIn");
  ws.replaceChildren();
  base.replaceChildren();
  for (const w of homeData.workspaces.filter((x) => x.exists)) {
    const o = el("option", "", `${w.name}  (${w.path})`); o.value = w.path; o.selected = w.path === homeWs; ws.append(o);
    for (const p of w.projects) {
      const b = el("option", "", `${p.name}  (${w.name})`); b.value = p.path; b.selected = p.current; base.append(b);
    }
  }
  $("projNameIn").value = "";
  $("projHint").textContent = "";
  $("projHint").classList.remove("bad");
  dlg.showModal();
  $("projNameIn").focus();
}
$("projCancel").addEventListener("click", () => $("projDlg").close());
$("projForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const name = $("projNameIn").value.trim(), hint = $("projHint");
  if (!/^[A-Za-z][A-Za-z0-9]{2,39}$/.test(name)) {
    hint.textContent = "3 to 40 letters and digits, starting with a letter (no spaces): Visualizer's rule for project names.";
    hint.classList.add("bad");
    return;
  }
  hint.classList.remove("bad");
  hint.textContent = "Creating…";
  $("projOk").disabled = true;
  try {
    const r = await api("/api/projects/create", { name, workspace: $("projWsIn").value, base: $("projBaseIn").value, open: true });
    if (!r.ok) { hint.textContent = r.say; hint.classList.add("bad"); return; }
    $("projDlg").close();
    toast(r.say);
    homeWs = $("projWsIn").value;
    await afterProjectChange(r.state);
    closeHome();
  } finally {
    $("projOk").disabled = false;
  }
});

$("btnAddWs").addEventListener("click", () => {
  $("wsPathIn").value = "";
  $("wsCreateIn").checked = false;
  $("wsHint").textContent = "";
  $("wsDlg").showModal();
  $("wsPathIn").focus();
});
$("wsCancel").addEventListener("click", () => $("wsDlg").close());
$("wsForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const r = await api("/api/workspaces/add", { path: $("wsPathIn").value, create: $("wsCreateIn").checked });
  if (!r.ok) { $("wsHint").textContent = r.say; $("wsHint").classList.add("bad"); return; }
  $("wsDlg").close();
  toast(r.say);
  homeWs = r.workspaces[r.workspaces.length - 1].path;
  homeData = r;
  drawWorkspaces();
  showProjects();
});

$("btnHome").addEventListener("click", () => ($("home").hidden ? openHome() : closeHome()));
$("btnCloseHome").addEventListener("click", closeHome);
$("btnBackToProjects").addEventListener("click", showProjects);
$("btnNewProject").addEventListener("click", newProjectDialog);
$("btnOpenProject").addEventListener("click", () => homeProject && enterProject(homeProject.path));
$("btnProjectNewForm").addEventListener("click", async () => {
  if (!homeProject) return;
  if (!homeProject.current) await enterProject(homeProject.path); else closeHome();
  $("btnNew").click();
});
$("btnRevealWs").addEventListener("click", () => api("/api/reveal", { path: homeWs }).then((r) => r.ok || toast(r.say)));
$("btnRevealProject").addEventListener("click", () => homeProject && api("/api/reveal", { path: homeProject.path }).then((r) => r.ok || toast(r.say)));
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !$("home").hidden && !document.querySelector("dialog[open]")) { e.preventDefault(); closeHome(); }
}, true);

// start on the home screen: workspace, then project, then its canvas (Esc or the open project goes straight back)
(async function homeInit() {
  for (let i = 0; i < 50 && !status; i++) await new Promise((r) => setTimeout(r, 100));
  updateCrumb();
  openHome();
})();
