// Visualizer project -> React app.
//   forms/<channel>/**/<form>.sm      -> src/forms/<Form>.jsx (JSX mirroring the widget tree) + <form>.widgets.json
//   templates/<channel>/segments/*.sm -> segment row templates (src/defs.json)
//   userwidgets/*/userwidgetmodel.sm  -> component trees (src/defs.json)
//   themes/<theme>/*.json             -> src/skins.css (one class per skin) + name -> kuid map
//   controllers/<channel>/**/<form>Controller(Actions).js -> copied unchanged, run by src/runtime/kony.js
import fs from "node:fs";
import path from "node:path";
import * as esbuild from "esbuild";

const read = (f) => JSON.parse(fs.readFileSync(f, "utf8").replace(/^﻿/, ""));
const walk = (dir, pred, out = []) => {
  if (!fs.existsSync(dir)) return out;
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, e.name);
    if (pred(p, e)) out.push(p);
    if (e.isDirectory() && !pred(p, e)) walk(p, pred, out);
  }
  return out;
};
// Visualizer's build-time preprocessor: //#ifdef X, //#ifndef X, //#else, //#endif, //#define X. Code for other
// platforms is dropped (kony_sdk.js has a variant per platform). Dropped lines stay as blank lines, so line
// numbers in errors match the project's files.
const PLATFORM = { desktop: ["desktopweb"], mobile: ["spa"], tablet: ["spa"] };
function preprocess(src, defines) {
  if (!/^\s*\/\/\s*#(ifdef|ifndef)\b/m.test(src)) return src;
  const defs = new Set(defines);
  const stack = [];                 // one [active] per open #ifdef
  const on = () => stack.every((x) => x[0]);
  return src.split("\n").map((line) => {
    const m = /^\s*\/\/\s*#(ifdef|ifndef|else|endif|define)\b\s*([A-Za-z0-9_]*)/.exec(line);
    if (!m) return on() ? line : "";
    const [, d, name] = m;
    if (d === "ifdef") stack.push([defs.has(name)]);
    else if (d === "ifndef") stack.push([!defs.has(name)]);
    else if (d === "else" && stack.length) stack[stack.length - 1][0] = !stack[stack.length - 1][0];
    else if (d === "endif") stack.pop();
    else if (d === "define" && on()) defs.add(name);
    return "";
  }).join("\n");
}
const readJs = (f, channel) => preprocess(fs.readFileSync(f, "utf8"), PLATFORM[channel] || [channel]);
const pascal = (s) => s.replace(/(^|[^A-Za-z0-9])([a-z])/g, (_, a, b) => b.toUpperCase()).replace(/[^A-Za-z0-9]/g, "");

function readSm(dir) {
  const w = {};
  for (const f of fs.readdirSync(dir)) if (f.endsWith(".json")) { const j = read(path.join(dir, f)); if (j && j.id && j.wType) w[j.id] = j; }
  return w;
}
// the top widget below a wrapper Form (templates, components)
const topOf = (w) => {
  const body = Object.values(w).filter((x) => x.wType !== "Form");
  const ids = new Set(body.map((x) => x.id));
  return body.find((x) => !ids.has(x.parent)) || null;
};

// ---- skins: Visualizer skin JSON -> CSS (rules as verified for Visualizer 25: colour RRGGBBAA with AA = opacity,
// desktopweb.font_size = % of the base font size (16px in Visualizer 25; 12px in older builds), desktopweb block wins)
function kColor(c) {
  if (typeof c !== "string" || !/^[0-9a-f]{6}([0-9a-f]{2})?$/i.test(c)) return null;
  const n = (i) => parseInt(c.slice(i, i + 2), 16);
  const a = c.length === 8 ? n(6) / 255 : 1;
  return a >= 1 ? `#${c.slice(0, 6).toLowerCase()}` : `rgba(${n(0)}, ${n(2)}, ${n(4)}, ${Math.round(a * 100) / 100})`;
}
function skinCss(j, baseFont) {
  const d = { ...j, ...(j.desktopweb && typeof j.desktopweb === "object" ? j.desktopweb : {}) };
  if (d.isCustomCSSEnabled && typeof d.customCSS === "string" && d.customCSS.trim()) return d.customCSS.replace(/\s+/g, " ").trim();
  const out = [];
  // ms_gradient as Visualizer writes it (SkinToCssConverter.js): background_color = {angle, colors, cs: [%...]}
  if (d.bg_type === "ms_gradient" && d.background_color && typeof d.background_color === "object") {
    const g = d.background_color, stops = (g.colors || []).map((c, i) => `${kColor(c) || "transparent"} ${g.cs ? g.cs[i] : Math.round(100 * i / ((g.colors.length - 1) || 1))}%`);
    if (stops.length) out.push(`background: linear-gradient(${g.angle ?? 180}deg, ${stops.join(", ")})`);
  } else if ((d.bg_type === "two" || d.bg_type === "ms_gradient") && (d.background_gradient_top_color || d.background_left_color)) {
    const a = kColor(d.background_gradient_top_color || d.background_left_color), b = kColor(d.background_gradient_bottom_color || d.background_right_color);
    if (a && b) out.push(`background: linear-gradient(${d.background_style !== "hg" ? "to bottom" : "to right"}, ${a}, ${b})`);
  } else if (d.bg_type === "image" && d.background_image) {
    // an image skin as the web build writes it (theme.js): url(images/x) no-repeat, and 100% 100% with enable_bg_size
    out.push(`background: url("images/${d.background_image}") no-repeat`);
    const stretch = (v) => v === true || v === "true";
    if (stretch(d.backgroundSize) || stretch(d.enable_bg_size)) out.push("background-size: 100% 100%");   // saved skins say backgroundSize
  } else if (d.background_color != null && kColor(d.background_color)) out.push(`background-color: ${kColor(d.background_color)}`);
  if (d.border_style && d.border_style !== "none" && Number(d.border_width)) {
    out.push(`border: ${Number(d.border_width)}px solid ${kColor(d.border_color) || "transparent"}`);
  } else out.push("border: 0");
  if (d.border_style === "rc") out.push(`border-radius: ${d.border_radius != null ? Number(d.border_radius) : 8}px`);
  else if (d.border_style === "custom" && d.border_radius != null) out.push(`border-radius: ${Number(d.border_radius) || 0}px`);
  if (d.shadow && typeof d.shadow === "object" && kColor(d.shadow.color)) {
    const v = d.shadow;
    out.push(`box-shadow: ${Number(v.x) || 0}px ${Number(v.y) || 0}px ${Number(v.br) || 0}px ${Number(v.nm) || 0}px ${kColor(v.color)}${v.inner ? " inset" : ""}`);
  }
  if (d.font_size != null || d.font_name) {
    const fam = d.font_name && !["None", "default", "iphoneSystem", "System"].includes(d.font_name) ? d.font_name : "Helvetica";
    out.push(`font: ${d.font_style || "normal"} ${d.font_weight === "bold" ? 700 : d.font_weight || 400} ${Math.round((Number(d.font_size) || 100) * baseFont) / 100}px ${/[ ,]/.test(fam) ? fam : `"${fam}"`}, Helvetica, Arial, sans-serif`);
  }
  if (d.font_color && kColor(d.font_color)) out.push(`color: ${kColor(d.font_color)}`);
  return out.join("; ");
}

// forms: convert only these (form ids, e.g. ["frmLogin"]); locale: the i18n locale for texts
export async function convert({ project, outDir, channel = "desktop", baseFont = null, forms: only = null, locale = "en_US" }) {
  project = path.resolve(project);
  outDir = path.resolve(outDir);
  const report = { project, forms: [], templates: 0, components: 0, skins: 0, images: 0, notes: [] };
  const props = fs.existsSync(path.join(project, "projectProperties.json")) ? read(path.join(project, "projectProperties.json")) : {};
  const theme = props.defaulttheme || "defaultTheme";
  // a project setting (12 in R21 Online Banking, 16 in AvenzaBank / Visualizer 25): skin font_size is a % of it
  baseFont = baseFont || +props.desktopwebbasefontsize || 16;
  report.baseFont = baseFont;
  fs.rmSync(path.join(outDir, "src"), { recursive: true, force: true });
  for (const d of ["src/forms", "src/controllers", "src/runtime", "src/modules", "src/components", "images", "fonts"]) fs.mkdirSync(path.join(outDir, d), { recursive: true });

  // runtime, copied so the app has no dependency on this tool
  const rt = path.join(path.dirname(new URL(import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1")), "..", "runtime");
  for (const f of fs.readdirSync(rt)) fs.copyFileSync(path.join(rt, f), path.join(outDir, "src/runtime", f));

  // skins
  const css = ["/* Generated by viz2react from themes/" + theme + " */",
    "body { margin: 0; font-family: Helvetica, Arial, sans-serif; } button, input, select, textarea { font: inherit; color: inherit; margin: 0; }",
    "input, select, textarea { background: transparent; border: 0; outline: none; } button { background: transparent; border: 0; padding: 0; }",
    "body.viz-loading::after { content: ''; position: fixed; inset: 0; background: rgba(255,255,255,.4); cursor: progress; }"];
  const byName = {}, defaults = {}, skinImages = new Set();
  for (const f of walk(path.join(project, "themes", theme), (p) => p.endsWith(".json"))) {
    const j = read(f);
    if (!j.kuid) continue;
    const dw = { ...j, ...(j.desktopweb && typeof j.desktopweb === "object" ? j.desktopweb : {}) };
    if (dw.bg_type === "image" && dw.background_image) skinImages.add(String(dw.background_image).toLowerCase());
    byName[path.basename(f, ".json")] = j.kuid;
    // the theme's default skin per widget type (defTextBoxNormal, defBtnNormal, slFbox, ...): what Visualizer
    // draws when a widget's skin is missing from the theme
    const n = path.basename(f, ".json");
    if (j.isDefaultSkin && j.wType && !/Focus|Placeholder|Splash|Watch|Hover|Disabled/i.test(n) && !defaults[j.wType]) defaults[j.wType] = j.kuid;
    css.push(`.skn-${j.kuid} { ${skinCss(j, baseFont)} }`);
    report.skins++;
  }
  // linked from index.html, not bundled: custom-CSS skins carry url()s and syntax only a browser tolerates
  fs.writeFileSync(path.join(outDir, "skins.css"), css.join("\n") + "\n");

  // templates and components (shared by all forms); only those the converted forms use are written
  const all = { templates: {}, components: {} };
  for (const sm of walk(path.join(project, "templates", channel, "segments"), (p) => p.endsWith(".sm"))) {
    const w = readSm(sm), top = topOf(w);
    if (!top) continue;
    all.templates[top.id] = { root: top.id, widgets: Object.fromEntries(Object.entries(w).filter(([, x]) => x.wType !== "Form")) };
  }
  for (const sm of walk(path.join(project, "userwidgets"), (p) => p.endsWith("userwidgetmodel.sm"))) {
    const w = readSm(sm), top = topOf(w);
    if (!top) continue;
    // custom properties' default values (uwProperties.json), set on every instance through the component's setters
    const upf = path.join(path.dirname(sm), "uwProperties.json");
    const custom = fs.existsSync(upf) ? (read(upf).definitions || {}).properties : null;
    const props = Object.fromEntries(((custom && custom.custom) || []).filter((p) => p.propertyKey && p.defaultValue !== undefined).map((p) => [p.propertyKey, p.defaultValue]));
    all.components[top.kuid] = { root: top.id, name: path.basename(path.dirname(sm)), props, widgets: Object.fromEntries(Object.entries(w).filter(([, x]) => x.wType !== "Form")) };
  }
  // images the widgets use; templates and components the forms reference (rowtemplate / sourceUserWidget)
  const imagesUsed = new Set(skinImages), usedT = new Set(), usedC = new Set();
  const noteImages = (w) => { for (const x of Object.values(w)) if (x._src_) imagesUsed.add(String(x._src_).toLowerCase()); };
  const noteRefs = (w) => {
    for (const x of Object.values(w)) {
      if (x.rowtemplate && !usedT.has(x.rowtemplate)) { usedT.add(x.rowtemplate); if (all.templates[x.rowtemplate]) noteRefs(all.templates[x.rowtemplate].widgets); }
      if (x.sourceUserWidget && !usedC.has(x.sourceUserWidget)) { usedC.add(x.sourceUserWidget); if (all.components[x.sourceUserWidget]) noteRefs(all.components[x.sourceUserWidget].widgets); }
    }
  };

  // forms
  const formDirs = walk(path.join(project, "forms", channel), (p) => p.endsWith(".sm"));
  const ctlFiles = walk(path.join(project, "controllers", channel), (p) => /Controller(Actions)?\.js$/.test(p));
  const forms = [];
  let startForm = null;
  for (const sm of formDirs) {
    const w = readSm(sm);
    const form = Object.values(w).find((x) => x.wType === "Form");
    if (!form) continue;
    noteImages(w);
    const id = form.id, Comp = pascal(id);
    if (only && !only.includes(id)) continue;
    if (props.desktopstartupformkey && form.kuid === props.desktopstartupformkey) startForm = id;
    noteRefs(w);
    fs.writeFileSync(path.join(outDir, "src/forms", id + ".widgets.json"), JSON.stringify(w));
    // JSX mirroring the tree
    const TAG = { FlexContainer: "Flex", FlexScrollContainer: "Flex", Label: "Label", RichText: "Label", Button: "Button", TextField: "TextField", TextArea: "TextField",
      ListBox: "ListBox", Image: "Image", Segment: "Segment", UserWidgetInstance: "Component", Calendar: "Calendar", Browser: "Browser", CheckBoxGroup: "CheckBoxGroup" };
    const types = new Map();
    const unknown = new Set();
    const jsx = (wid, depth, top) => {
      const x = w[wid];
      if (!x) return [];
      const tag = TAG[x.wType] || "Widget";
      if (!TAG[x.wType]) unknown.add(x.wType);
      types.set(x.wType, (types.get(x.wType) || 0) + 1);
      const pad = "  ".repeat(depth);
      const pl = top ? " parentLayout={parentLayout}" : "";
      const kids = x.wType === "FlexContainer" || x.wType === "FlexScrollContainer" ? (x.children || []).flatMap((c) => jsx(c, depth + 1, false)) : [];
      return kids.length ? [`${pad}<${tag} id="${wid}"${pl}>`, ...kids, `${pad}</${tag}>`] : [`${pad}<${tag} id="${wid}"${pl} />`];
    };
    const body = (form.children || []).flatMap((c) => jsx(c, 3, true));
    fs.writeFileSync(path.join(outDir, "src/forms", Comp + ".jsx"), [
      `// Generated by viz2react from ${path.relative(project, sm).split(path.sep).join("/")} (${Object.keys(w).length} widgets)`,
      `import React from "react";`,
      `import { Flex, Label, Button, TextField, ListBox, Image, Segment, Component, Browser, CheckBoxGroup, Calendar, Widget } from "../runtime/viz.jsx";`,
      ``,
      `export default function ${Comp}({ parentLayout }) {`,
      `  return (`,
      `    <>`,
      ...body,
      `    </>`,
      `  );`,
      `}`,
      ``,
    ].join("\n"));
    // the controller and its actions, copied unchanged
    const ctl = ctlFiles.find((f) => path.basename(f) === id + "Controller.js");
    const act = ctlFiles.find((f) => path.basename(f) === id + "ControllerActions.js");
    for (const [f, kind] of [[ctl, "Controller"], [act, "ControllerActions"]]) {
      if (f) fs.writeFileSync(path.join(outDir, "src/controllers", `${id}${kind}.kjs`), readJs(f, channel));
      else fs.writeFileSync(path.join(outDir, "src/controllers", `${id}${kind}.kjs`), "define({});\n");
    }
    if (!ctl) report.notes.push(`${id}: no controller file`);
    if (unknown.size) report.notes.push(`${id}: widget types without a React component yet: ${[...unknown].join(", ")}`);
    forms.push({ id, Comp });
    report.forms.push({ form: id, widgets: Object.keys(w).length, types: Object.fromEntries(types), controller: !!ctl });
  }
  if (!startForm && forms.length) { startForm = forms[0].id; if (!only) report.notes.push(`start form not found in projectProperties; using ${startForm}`); }

  const defs = { templates: {}, components: {} };
  for (const t of usedT) if (all.templates[t]) { defs.templates[t] = all.templates[t]; noteImages(all.templates[t].widgets); } else report.notes.push(`row template ${t} not found`);
  for (const k of usedC) if (all.components[k]) { defs.components[k] = all.components[k]; noteImages(all.components[k].widgets); } else report.notes.push(`component ${k} not found in userwidgets/`);
  report.templates = Object.keys(defs.templates).length;
  report.components = Object.keys(defs.components).length;
  fs.writeFileSync(path.join(outDir, "src/defs.json"), JSON.stringify(defs));
  // each used component's own controller and actions (userwidgets/<ns>/modules/require/<Name>Controller.js), unchanged
  report.componentControllers = [];
  for (const [kuid, c] of Object.entries(defs.components)) {
    const name = c.name.split(".").pop();
    for (const kind of ["Controller", "ControllerActions"]) {
      const f = path.join(project, "userwidgets", c.name, "modules", "require", name + kind + ".js");
      if (fs.existsSync(f)) fs.writeFileSync(path.join(outDir, "src/components", `${c.name}${kind}.kjs`), readJs(f, channel));
    }
    if (fs.existsSync(path.join(outDir, "src/components", `${c.name}Controller.kjs`))) report.componentControllers.push({ kuid, ns: c.name });
  }

  // texts: the project's i18n.json, one locale
  let i18n = {};
  if (fs.existsSync(path.join(project, "i18n.json"))) {
    const j = read(path.join(project, "i18n.json"));
    const L = j.locales || j;
    const loc = L[locale] || L.en_US || L.en || Object.values(L)[0] || {};
    i18n = loc.i18nStrings || loc;
  }
  fs.writeFileSync(path.join(outDir, "src/i18n.json"), JSON.stringify(i18n));
  report.i18n = Object.keys(i18n).length;

  // fonts the skins name (resources/fonts/Desktop_web/<font>.ttf) as @font-face
  const fontFiles = walk(path.join(project, "resources", "fonts"), (p) => /\.(ttf|otf|woff2?)$/i.test(p))
    .sort((a, b) => (/Desktop_web/i.test(b) ? 1 : 0) - (/Desktop_web/i.test(a) ? 1 : 0));
  const fontCss = [];
  const fontsDone = new Set();
  for (const f of fontFiles) {
    const name = path.basename(f).replace(/\.[^.]+$/, "");
    if (fontsDone.has(name.toLowerCase())) continue;
    fontsDone.add(name.toLowerCase());
    fs.copyFileSync(f, path.join(outDir, "fonts", path.basename(f)));
    fontCss.push(`@font-face { font-family: "${name}"; src: url("fonts/${path.basename(f)}"); }`);
  }
  report.fonts = fontCss.length;
  fs.writeFileSync(path.join(outDir, "fonts.css"), fontCss.join("\n") + "\n");

  // The app's code outside forms, unchanged, in app-modules.js (a plain script next to the bundle):
  //  - AMD modules by path, run on first require: modules/require/** and mvcextensions/** (MDA modules:
  //    presentation / business controllers, managers)
  //  - each MDA module's Config/ModuleConfig.json, as the <Module>Config global a Visualizer build generates
  //    (konymvcextns.js reads eval(name + "Config")); Forms become the channel's list
  //  - global scripts (modules/*.js), all of them, as Visualizer loads them: the platform libraries the
  //    project ships first (Fabric SDK, MDA framework), then the rest by name
  const posix = (p) => p.split(path.sep).join("/");
  const sources = {};
  for (const root of [path.join(project, "modules", "require"), path.join(project, "mvcextensions")])
    for (const f of walk(root, (p) => p.endsWith(".js"))) sources[posix(path.relative(root, f)).replace(/\.js$/, "")] = readJs(f, channel);
  // a used component's own modules (keyed <component>/<file>): its DAOs and helpers, required as "./x"
  for (const c of Object.values(defs.components)) {
    const root = path.join(project, "userwidgets", c.name, "modules", "require");
    for (const f of walk(root, (p) => p.endsWith(".js"))) sources[c.name + "/" + posix(path.relative(root, f)).replace(/\.js$/, "")] = readJs(f, channel);
  }
  const configs = {};
  for (const f of walk(path.join(project, "mvcextensions"), (p) => path.basename(p) === "ModuleConfig.json")) {
    const c = read(f);
    const forms = c.Forms && !Array.isArray(c.Forms) ? Object.values(c.Forms[channel] || {}) : c.Forms || [];
    // manager modules list only a business controller; the framework expects every section (empty = default)
    const pc = c.PresentationControllerConfig || {};
    for (const k of Object.keys(pc)) pc[k] = { PresentationControllerClass: "", PresentationExtensions: [], ...pc[k] };
    if (!pc.Default) pc.Default = { PresentationControllerClass: "", PresentationExtensions: [] };
    const bc = { BusinessControllerClass: "", CommandHandler: [], ...(c.BusinessControllerConfig || {}) };
    configs[c.ModuleName || path.basename(path.dirname(path.dirname(f)))] = { ...c, Forms: forms, PresentationControllerConfig: pc, BusinessControllerConfig: bc };
  }
  const FIRST = ["kony_sdk", "konylibrary", "konymvcextns"];
  const globals = walk(path.join(project, "modules"), (p) => p.endsWith(".js") && path.dirname(p) === path.join(project, "modules"))
    .map((f) => [path.basename(f, ".js"), readJs(f, channel)])
    .sort((a, b) => (FIRST.indexOf(a[0]) + 1 || 99) - (FIRST.indexOf(b[0]) + 1 || 99) || a[0].localeCompare(b[0]));
  fs.writeFileSync(path.join(outDir, "app-modules.js"), [
    `// Generated by viz2react: the project's modules, MDA module configs and global scripts, unchanged`,
    `window.__vizSources = ${JSON.stringify(sources)};`,
    `window.__vizModuleConfigs = ${JSON.stringify(configs)};`,
    `window.__vizGlobals = ${JSON.stringify(globals)};`,
    // the appConfig global a Visualizer build generates; Fabric details (keys, service URL) are not in the
    // project, so service calls fail until a Fabric app is configured here
    `window.appConfig = ${JSON.stringify({ appId: props.appidkey || path.basename(project), appName: props.appnamekey || props.appidkey || path.basename(project),
      appVersion: props.appversionkey || "1.0.0", runtimeAppVersion: props.appversionkey || "1.0.0", appKey: "", appSecret: "", serviceUrl: "", url: "",
      secureurl: "", isturlbase: "", svcDoc: null, eventTypes: [], isSSOEnabled: false })};`,
    ``,
  ].join("\n"));
  report.modules = Object.keys(sources).length;
  report.mdaModules = Object.keys(configs).length;
  report.globals = globals.map(([k]) => k);

  // app events (projectProperties ide_appEvents.<channel>): preappinit / postappinit run before the start form
  const appEvents = (props.ide_appEvents && props.ide_appEvents[channel]) || {};
  const evFile = path.join(project, "studioactions", channel, "appEvents.js");
  const hasEvents = fs.existsSync(evFile) && (appEvents.preappinit || appEvents.postappinit);
  if (hasEvents) fs.writeFileSync(path.join(outDir, "src", "appEvents.kjs"), readJs(evFile, channel));
  report.appEvents = hasEvents ? Object.keys(appEvents) : [];
  // (appEvents is projectProperties' map; the generated code's appEvents is the actions module)

  // images
  const imgFiles = walk(path.join(project, "resources"), (p) => /\.(png|jpe?g|gif|svg|webp)$/i.test(p));
  const images = {};
  for (const f of imgFiles) {
    const name = path.basename(f).toLowerCase();
    if (!imagesUsed.has(name) || images[name]) continue;
    fs.copyFileSync(f, path.join(outDir, "images", path.basename(f)));
    images[name] = "images/" + path.basename(f);
    report.images++;
  }
  for (const n of imagesUsed) if (!images[n]) report.notes.push(`image ${n} not found in resources/`);

  // app entry: register forms with their controllers, route per form
  const main = [
    `// Generated by viz2react: ${forms.length} forms from ${path.basename(project)}; start form ${startForm}`,
    `import React from "react";`,
    `import { createRoot } from "react-dom/client";`,
    `import { HashRouter, Routes, Route, Navigate, useParams, useNavigate, useLocation } from "react-router-dom";`,
    `import { app, define, kony, constants, requireShim } from "./runtime/kony.js";`,
    `import { FormHost, definitions } from "./runtime/viz.jsx";`,
    `import defs from "./defs.json";`,
    `import i18n from "./i18n.json";`,
    `import { modules, guard, installOfflineFabric } from "./runtime/kony.js";`,
    ...(hasEvents ? [`import appEventsSrc from "./appEvents.kjs";`] : []),
    ...report.componentControllers.flatMap((c, i) => [`import compCtl${i} from "./components/${c.ns}Controller.kjs";`,
      ...(fs.existsSync(path.join(outDir, "src/components", `${c.ns}ControllerActions.kjs`)) ? [`import compAct${i} from "./components/${c.ns}ControllerActions.kjs";`] : [])]),
    ...forms.flatMap((f) => [
      `import ${f.Comp} from "./forms/${f.Comp}.jsx";`,
      `import ${f.Comp}Widgets from "./forms/${f.id}.widgets.json";`,
      `import ${f.Comp}Ctl from "./controllers/${f.id}Controller.kjs";`,
      `import ${f.Comp}Act from "./controllers/${f.id}ControllerActions.kjs";`,
    ]),
    ``,
    `app.i18n = i18n;`,
    `app.locale = ${JSON.stringify(locale)};`,
    `app.responsive = ${props.enableResponsive !== false};`,
    `modules.sources = window.__vizSources || {};`,
    `for (const [name, config] of Object.entries(window.__vizModuleConfigs || {})) window[name + "Config"] = config;`,
    `const named = (src, name) => src + "\\n//# sourceURL=viz/" + name + ".js";     // stack traces name the module`,
    `for (const [name, src] of window.__vizGlobals || []) guard("global script " + name, () => (0, eval)(named(src, "global/" + name)));`,
    `if (!window.appConfig || !window.appConfig.serviceUrl) installOfflineFabric();`,
    `window.__vizSkinByName = ${JSON.stringify(byName)};`,
    `window.__vizSkinKnown = new Set(${JSON.stringify(Object.values(byName))});`,
    `window.__vizDefaultSkin = ${JSON.stringify(defaults)};`,
    `window.__vizImages = ${JSON.stringify(images)};`,
    `// the original controller code runs unchanged (not as an ES module: Visualizer code is not strict-mode code)`,
    `const load = (src, name, base = "") => () => {`,
    `  const was = modules.base;`,
    `  modules.base = base;`,
    `  try { new Function("define", "kony", "constants", "require", named(src, name))(define, kony, constants, requireShim); return define.last; }`,
    `  finally { modules.base = was; }`,
    `};`,
    `const templates = definitions(defs.templates), components = definitions(defs.components);`,
    ...report.componentControllers.flatMap((c, i) => {
      const hasAct = fs.existsSync(path.join(outDir, "src/components", `${c.ns}ControllerActions.kjs`));
      return [`components[${JSON.stringify(c.kuid)}].controller = load(compCtl${i}, "${c.ns}Controller", "${c.ns}");`, hasAct ? `components[${JSON.stringify(c.kuid)}].actions = load(compAct${i}, "${c.ns}ControllerActions", "${c.ns}");` : ""];
    }).filter(Boolean),
    `const VIEWS = {};`,
    ...forms.map((f) => `app.forms.${f.id} = { widgets: ${f.Comp}Widgets, controller: load(${f.Comp}Ctl, "${f.id}Controller"), actions: load(${f.Comp}Act, "${f.id}ControllerActions"), templates, components }; VIEWS.${f.id} = ${f.Comp};`),
    ``,
    ...(hasEvents ? [
      `// the app's start-up events, before the first form`,
      `const appEvents = guard("appEvents", load(appEventsSrc, "appEvents")) || {};`,
      // deeplink (appservice) runs at every desktop-web launch, with no deeplink path for a plain start
      ...["preappinit", "postappinit", "deeplink"].filter((e) => appEvents[e]).map((e) =>
        `if (typeof appEvents.${appEvents[e]} === "function") guard("${e}", () => appEvents.${appEvents[e]}(${e === "deeplink" ? `{ deeplinkpath: "", formID: "" }` : "{}"}));`),
      ``,
    ] : []),
    `// navigation contexts stay in memory (MDA contexts carry presenter objects history state cannot hold)`,
    `const contexts = {};`,
    `function FormRoute() {`,
    `  const { form } = useParams();`,
    `  const location = useLocation();`,
    `  const navigate = useNavigate();`,
    `  app.navigate = (formId, context) => { app.previous = app.current; contexts[formId] = context; navigate("/" + formId); };`,
    `  if (!app.forms[form]) return <Navigate to="/${startForm}" replace />;`,
    `  app.current = form;`,
    `  return <FormHost formId={form} context={contexts[form]} navKey={location.key} View={VIEWS[form]} />;`,
    `}`,
    ``,
    `createRoot(document.getElementById("root")).render(`,
    `  <HashRouter>`,
    `    <Routes>`,
    `      <Route path="/:form" element={<FormRoute />} />`,
    `      <Route path="*" element={<Navigate to="/${startForm}" replace />} />`,
    `    </Routes>`,
    `  </HashRouter>`,
    `);`,
    ``,
  ];
  fs.writeFileSync(path.join(outDir, "src/main.jsx"), main.join("\n"));
  fs.writeFileSync(path.join(outDir, "index.html"), `<!doctype html>\n<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>${path.basename(project)}</title><link rel="stylesheet" href="fonts.css"><link rel="stylesheet" href="skins.css"></head>\n<body><div id="root"></div><script src="app-modules.js"></script><script src="bundle.js"></script></body></html>\n`);

  // build
  const nm = path.join(path.dirname(rt), "node_modules");
  await esbuild.build({ entryPoints: [path.join(outDir, "src/main.jsx")], bundle: true, outfile: path.join(outDir, "bundle.js"), jsx: "automatic",
    loader: { ".kjs": "text", ".json": "json" }, nodePaths: [nm], define: { "process.env.NODE_ENV": '"production"' }, logLevel: "warning" });
  report.startForm = startForm;
  fs.writeFileSync(path.join(outDir, "report.json"), JSON.stringify(report, null, 1));
  return report;
}
