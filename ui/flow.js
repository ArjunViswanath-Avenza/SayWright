// ---------- agent flow: what each stage of a build did, live, from the link (or screenshot) to the finished form ----------
// Every stage is code except the command engine's fallback, which is the local model; the panel says which ran.
// Loaded after app.js (uses $, el, showTab, state).
const FLOW = {
  figma: [
    { id: "input", title: "Figma links", who: "You", desc: "A frame link per screen size. The widest builds the form; the others set tablet and phone." },
    { id: "read", title: "Figma reader", who: "Code · Figma API", desc: "Reads each frame's layers: boxes, text and its styles, colours, borders, icons, and a picture of the frame." },
    { id: "plan", title: "Layout planner", who: "Code", desc: "Turns layers into Visualizer structure: containers, rows and columns, widths, skins, field types, and what changes on tablet and phone." },
    { id: "prompt", title: "Prompt", who: "Hand-over", desc: "The plan as plain commands, one per line: the same language you can type or say. Editable in the Image agent card." },
    { id: "engine", title: "Command engine", who: "Rules · local model only as fallback", desc: "Reads each line into edit operations, checks them against the form, and applies them. Undoable, logged." },
    { id: "writer", title: "Form writer + canvas", who: "Code · viz2react", desc: "Writes the form as Visualizer .sm JSON with the project's templates and skins, and renders it with the React runtime." },
    { id: "check", title: "Quality check", who: "Code · headless Chrome", desc: "Renders the form at 1366, 1024, 640 and 360 px and looks for clipped, overlapping, spilling and off-screen widgets; grows panels that spill." },
    { id: "fit", title: "Fit to Figma", who: "Code · measure and correct", desc: "Measures every text and panel against the tablet and phone frames, corrects positions and sizes (up to 5 passes), and keeps the result only if it lands closer." },
    { id: "heights", title: "Visualizer rules", who: "Code", desc: "Heights Visualizer keeps when it saves the form, and a lint for what Visualizer's runtime does differently from the canvas." },
    { id: "result", title: "Form ready", who: "Result", desc: "Built and checked. Compare with Figma, adjust by voice, then Save to Visualizer." },
  ],
  image: [
    { id: "input", title: "Screenshots", who: "You", desc: "A screenshot per screen size. The widest builds the form; the others set tablet and phone." },
    { id: "read", title: "Screenshot reader", who: "Code · OCR + pixels", desc: "Finds text (local OCR), boxes, borders, colours and icons in the picture." },
    { id: "plan", title: "Layout planner", who: "Code", desc: "Turns what was found into Visualizer structure: rows and columns, widths, skins, and tablet and phone changes." },
    { id: "prompt", title: "Prompt", who: "Hand-over", desc: "The plan as plain commands, one per line. Editable in the Image agent card." },
    { id: "engine", title: "Command engine", who: "Rules · local model only as fallback", desc: "Reads each line into edit operations, checks them, and applies them." },
    { id: "writer", title: "Form writer + canvas", who: "Code · viz2react", desc: "Writes the Visualizer .sm form and renders it with the React runtime." },
    { id: "check", title: "Quality check", who: "Code · headless Chrome", desc: "Renders at four widths and grows panels that spill." },
    { id: "fit", title: "Fit to Figma", who: "Figma builds only", desc: "Needs Figma frames to measure against." },
    { id: "heights", title: "Visualizer rules", who: "Code", desc: "Heights Visualizer keeps on save, and the runtime lint." },
    { id: "result", title: "Form ready", who: "Result", desc: "Built and checked." },
  ],
};
// what passes from one stage to the next (shown on the arrow)
const FLOW_EDGE = { read: "frame links", plan: "layers", prompt: "plan", engine: "command lines", writer: "checked edits",
  check: ".sm form, rendered", fit: "form + problems", heights: "corrections", result: "final form" };

let flow = { source: "figma", stages: {}, started: null, timer: null };

function flowStart(source, inputFacts = []) {
  flow = { source, stages: {}, started: performance.now(), timer: null };
  flowSet("input", { status: "done", facts: inputFacts });
  showTab("flow");
  clearInterval(flow.timer);
  flow.timer = setInterval(() => { if (Object.values(flow.stages).some((s) => s.status === "run")) drawFlow(); }, 500);
}

function flowSet(id, patch) {
  const s = flow.stages[id] || (flow.stages[id] = { status: "wait", facts: [] });
  if (patch.status === "run" && s.status !== "run") s.t0 = performance.now();
  if (patch.status && patch.status !== "run" && s.status === "run" && patch.ms == null) patch.ms = performance.now() - s.t0;
  Object.assign(s, patch);
  drawFlow();
}

function flowEnd() { clearInterval(flow.timer); drawFlow(); }

const flowSecs = (ms) => (ms == null ? "" : ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`);

function drawFlow() {
  const box = $("flow");
  if (!box || box.hidden) return;
  const stages = FLOW[flow.source] || FLOW.figma;
  box.replaceChildren();
  const head = el("div", "flow-head");
  const any = Object.keys(flow.stages).length > 0;
  head.append(el("div", "flow-title", any ? `Build from ${flow.source === "figma" ? "Figma" : "screenshots"}` : "How a build runs"),
    el("div", "small muted", any ? (flow.stages.result && flow.stages.result.status === "done" ? "Finished. Click a stage for details." : "Running… click a stage for details.")
      : "Give the Image agent a Figma link or screenshots and press Build form: each stage lights up as it runs."));
  box.append(head);
  stages.forEach((st, i) => {
    const s = flow.stages[st.id] || { status: any ? "wait" : "idle", facts: [] };
    if (i > 0) {
      const edge = el("div", "flow-edge" + (s.status === "wait" || s.status === "idle" ? "" : " live"));
      edge.append(el("span", "", s.edge || FLOW_EDGE[st.id] || ""));
      box.append(edge);
    }
    const node = el("details", `flow-node ${s.status}`);
    if (s.status === "run" || s.status === "fail") node.open = true;
    const sum = el("summary");
    const num = el("span", "flow-num", s.status === "done" ? "✓" : s.status === "fail" ? "!" : s.status === "skip" ? "–" : String(i + 1));
    const title = el("span", "flow-t");
    title.append(el("b", "", st.title), el("span", "flow-who", s.who || st.who));
    const right = el("span", "flow-time", s.status === "run" ? `${flowSecs(performance.now() - s.t0)}…` : s.status === "skip" ? "skipped" : flowSecs(s.ms));
    sum.append(num, title, right);
    node.append(sum);
    const facts = el("ul", "flow-facts");
    (s.facts || []).filter(Boolean).forEach((f) => facts.append(el("li", "", f)));
    if (facts.childElementCount) node.append(facts);
    const body = el("div", "flow-body");
    body.append(el("p", "small muted", st.desc));
    if (s.detail) {
      const pre = el("pre", "flow-detail", s.detail);
      body.append(pre);
    }
    node.append(body);
    box.append(node);
  });
}

// ---- what the build steps report, turned into stage facts ----
function flowFromFigma(res, slots) {
  const st = res.stages || {}, r = st.read || {}, p = st.plan || {};
  const frames = Object.entries(res.frames || {}).map(([bp, f]) => `${bp[0].toUpperCase()}${bp.slice(1)}: ${f.name} (${f.w} px)`);
  const L = r.layers || {};
  const iconBits = [r.icons != null && `${r.icons} icons exported`, r.missing_icons ? `${r.missing_icons} icons not exported (Figma's limit)` : ""].filter(Boolean).join(", ");
  flowSet("read", { status: "done", ms: r.ms, facts: [...frames, `${L.panel || 0} boxes, ${L.text || 0} texts, ${L.image || 0} icons and pictures`, iconBits,
    r.cached ? "Everything came from the saved copy: no Figma calls" : "", r.drawn ? "Frame picture drawn from its layers (Figma would not export it)" : ""],
    detail: r.note || "" });
  const k = res.kinds || {};
  const bps = (p.breakpoints || []).map((b) => b[0].toUpperCase() + b.slice(1));
  flowSet("plan", { status: "done", ms: p.ms, edge: `${(L.panel || 0) + (L.text || 0) + (L.image || 0)} layers`,
    facts: [[k.flex && `${k.flex} containers`, k.label && `${k.label} labels`, k.button && `${k.button} buttons`, k.text && `${k.text} inputs`, k.image && `${k.image} images`].filter(Boolean).join(", "),
      k.skin ? `${k.skin} new skins` : "",
      p.pages ? `A page per size: ${Object.entries(p.pages).map(([b, n]) => `${b} ${n} lines`).join(", ")}; each page shows only on its own size`
        : bps.length ? `${bps.join(" and ")} layout from their own frames` : "No tablet or phone frame: those follow the rules",
      observedFacts(res.observed)] });
  flowPrompt(res.lines);
}

function flowFromImage(res) {
  const k = res.kinds || {};
  flowSet("read", { status: "done", ms: (res.seconds || 0) * 1000, facts: ["Text by local OCR, boxes and colours from the pixels", "Reading and planning are one step here"] });
  flowSet("plan", { status: "done", ms: 0, facts: [[k.flex && `${k.flex} containers`, k.label && `${k.label} labels`, k.button && `${k.button} buttons`, k.text && `${k.text} inputs`].filter(Boolean).join(", "), observedFacts(res.observed)] });
  flowPrompt(res.lines);
}

function observedFacts(o) {
  if (!o || !Object.keys(o).length) return "";
  return Object.entries(o).map(([bp, v]) => `${bp}: ${typeof v === "string" ? v : (v.say || v.summary || "").toString()}`).filter((x) => !x.endsWith(": ")).join(" · ").slice(0, 200);
}

function flowPrompt(lines) {
  const kinds = { add: 0, bp: 0, skin: 0, other: 0 };
  lines.forEach((l) => { if (/^on (tablet|mobile)\b/i.test(l)) kinds.bp++; else if (/^(create|give)\b.*\bskin\b/i.test(l)) kinds.skin++; else if (/^add\b/i.test(l)) kinds.add++; else kinds.other++; });
  flowSet("prompt", { status: "done", ms: 0, edge: "plan",
    facts: [`${lines.length} lines: ${kinds.add} adds, ${kinds.skin} skins, ${kinds.bp} tablet/phone settings, ${kinds.other} other`],
    detail: lines.slice(0, 400).join("\n") + (lines.length > 400 ? `\n… ${lines.length - 400} more (all of it is in the Image agent card)` : "") });
}

// the command engine, line by line
function flowEngineStart(n) {
  flow.engine = { n, done: 0, paths: {}, failed: [] };
  flowSet("engine", { status: "run", edge: `${n} command lines`, facts: [`0 of ${n}`] });
  flowSet("writer", { status: "run", facts: ["Writes and redraws as the lines run"] });
}
function flowEngineStep(i, n, res, line) {
  const e = flow.engine;
  if (!e) return;
  e.done = i + 1;
  const path = (res && res.path) || "form";      // new form, select: form commands the rules read
  e.paths[path] = (e.paths[path] || 0) + 1;
  if (!res || res.ok === false) e.failed.push(`${line}\n   → ${(res && res.say) || "failed"}`);
  if (i % 10 === 0 || i === n - 1) flowSet("engine", { facts: [`${e.done} of ${n}`, pathFacts(e.paths)] });
}
function pathFacts(paths) {
  const names = { rules: "rules", patterns: "patterns", panel: "direct edits", skin: "skin maker", model: "local model", needs_model: "not understood",
    image: "image placer", breakpoint: "tablet/phone settings", form: "form commands" };
  return "Read by " + Object.entries(paths).sort((a, b) => b[1] - a[1]).map(([k, v]) => `${names[k] || k} ${v}`).join(" · ");
}
function flowEngineEnd(widgets) {
  const e = flow.engine || { n: 0, done: 0, paths: {}, failed: [] };
  const model = e.paths.model || 0;
  flowSet("engine", { status: e.failed.length ? "fail" : "done", who: model ? `Rules · local model for ${model} line${model > 1 ? "s" : ""}` : "Rules and patterns · no AI model needed",
    facts: [`${e.n - e.failed.length} of ${e.n} lines applied`, pathFacts(e.paths)], detail: e.failed.length ? "Lines that did not apply:\n" + e.failed.join("\n") : "" });
  const c = (state && state.canvas) || {};
  // it runs alongside the engine (every few lines), so its time is the engine's; say what one write + render takes
  flowSet("writer", { status: "done", ms: flow.stages.engine && flow.stages.engine.ms, edge: "checked edits",
    facts: [`${widgets ?? c.widgets ?? "?"} widgets in ${state ? state.form : "the form"}.sm`, c.ms != null ? `One write and render: ${c.ms} ms` : ""] });
}

function flowCheck(r) {
  if (!r || !r.ok) { flowSet("check", { status: "fail", facts: [(r && r.say) || "The check could not run"] }); return; }
  const t = r.timings || {};
  const order = { Desktop: 0, Tablet: 1, Mobile: 2 };
  const widths = Object.values(r.widths || {}).sort((a, b) => (order[a.name] ?? 3) - (order[b.name] ?? 3))
    .map((w) => `${w.name}: ${w.problems ? `${w.problems} to look at` : "clean"}`);
  flowSet("check", { status: "done", ms: t.check, facts: [...widths, r.grown ? `${r.grown} panels grown so nothing spills` : ""] });
  const f = r.fitted || {};
  const bpName = { b2: "Tablet", b3: "Phone" };
  const fits = ["b2", "b3"].filter((b) => f[b]).map((b) => {
    const x = f[b], before = x.before && x.before.mean, after = x.after && x.after.mean;
    return `${bpName[b]}: ${before != null ? before.toFixed(1) : "?"} → ${after != null ? after.toFixed(1) : "?"} px from the frame, ${x.kept ? "kept" : "not kept (no clear gain)"}`;
  });
  if (flow.source !== "figma") flowSet("fit", { status: "skip", facts: ["Only with Figma frames"] });
  else if (!fits.length) flowSet("fit", { status: "skip", ms: t.fit, facts: [f.error || "No tablet or phone frame to fit to"] });
  else flowSet("fit", { status: "done", ms: t.fit, facts: [...fits, f.undone ? `Undone: ${f.undone}` : ""] });
  const heights = f.heights || [];
  const viz = r.visualizer || [];
  flowSet("heights", { status: "done", ms: t.heights, facts: [heights.length ? `${heights.length} heights set so Visualizer keeps them` : "No heights to change",
    viz.length ? `${viz.length} things Visualizer would draw differently` : "No known differences in Visualizer"],
    detail: [...heights, ...viz.map((v) => v.say)].join("\n") });
}

function flowResult(b, totalSecs) {
  const c = (b && b.check) || {};
  flowSet("result", { status: "done", ms: totalSecs * 1000, edge: "final form",
    facts: [`${b.widgets ?? "?"} widgets, ${b.steps} steps${b.failed ? `, ${b.failed} failed` : ""}`, c.match != null ? `Looks ${c.match}% like the ${flow.source === "figma" ? "Figma frame" : "screenshot"}` : "",
      `Total ${totalSecs.toFixed(1)} s`] });
  flowEnd();
}

document.querySelector('[data-tab="flow"]').addEventListener("click", () => setTimeout(drawFlow));
