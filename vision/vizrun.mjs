// A form as Visualizer's own desktop-web runtime draws it (not the viz2react canvas): serves a headless Visualizer build
// (vizbuild.py: Visualizer's BuildManager in CI mode) and reads it in headless Chrome.
//   node vision/vizrun.mjs <built app dir with index.html> <form> <out dir> [widths=1366,768,390]
// Prints {width: {id: {box, text, tbox, lines, skinned, tag, leaf}}} like boxes.mjs (ids from the runtime's kwp="<form>_<id>"),
// and writes <out>/<form>-viz-<width>.png full page.
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { launch } from "./boxes.mjs";

const [appDir, form, outDir, widthsArg = "1366,768,390"] = process.argv.slice(2);
fs.mkdirSync(outDir, { recursive: true });
const types = { ".html": "text/html", ".js": "application/javascript", ".css": "text/css", ".png": "image/png", ".jpg": "image/jpeg",
  ".svg": "image/svg+xml", ".ttf": "font/ttf", ".woff": "font/woff", ".woff2": "font/woff2", ".json": "application/json", ".gif": "image/gif" };
const root = path.resolve(appDir);
const server = http.createServer((req, res) => {
  const p = path.join(root, decodeURIComponent(req.url.split("?")[0].split("#")[0]).replace(/^\/+/, "") || "index.html");
  if (!p.startsWith(root) || !fs.existsSync(p) || fs.statSync(p).isDirectory()) { res.writeHead(404); res.end(); return; }
  res.writeHead(200, { "content-type": types[path.extname(p).toLowerCase()] || "application/octet-stream" });
  fs.createReadStream(p).pipe(res);
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const port = server.address().port;
const browser = await launch();
const page = await browser.newPage();
const errors = [];
page.on("pageerror", (e) => errors.push(String(e.message).slice(0, 200)));
const out = {};
for (const width of widthsArg.split(",").map(Number)) {
  await page.setViewport({ width, height: 1000 });
  await page.goto("about:blank");
  await page.goto(`http://127.0.0.1:${port}/index.html#_${form}`, { waitUntil: "networkidle0", timeout: 90000 });
  // the app opens its start form: go to the one asked for with the runtime's own navigation
  await page.waitForFunction(() => window.kony && kony.mvc && document.querySelector("[kwp]"), { timeout: 30000 }).catch(() => {});
  await page.evaluate((f) => {
    if (document.querySelector(`[kwp^="${f}_"]`)) return;
    try { new kony.mvc.Navigation(f).navigate(); } catch (e) { window.__navError = String(e); }
  }, form);
  await page.waitForFunction((f) => document.querySelector(`[kwp^="${f}_"]`), { timeout: 30000 }, form).catch(() => {});
  await page.evaluate(() => document.fonts.ready);
  await new Promise((r) => setTimeout(r, 800));
  out[width] = await page.evaluate((form) => {
    const shown = (el) => { for (let e = el; e && e.nodeType === 1; e = e.parentElement) { const s = getComputedStyle(e); if (s.display === "none" || s.visibility === "hidden") return false; } return true; };
    const res = {};
    // the form scrolls inside its own container: boxes in page coordinates of the scrolled content
    for (const el of document.querySelectorAll("[kwp]")) {
      const m = el.getAttribute("kwp").match(new RegExp("^" + form + "_([A-Za-z0-9]+)$"));
      if (!m || !shown(el)) continue;
      const r = el.getBoundingClientRect();
      if (r.width < 1 || r.height < 1) continue;
      const leaf = !el.querySelector("[kwp]");
      const tag = el.tagName.toLowerCase();
      let text = "", tbox = null, lines = 0;
      if (leaf) {
        const input = el.matches("input,textarea,select") ? el : el.querySelector("input,textarea,select");
        text = input ? (input.value || input.placeholder || (input.options && input.options[input.selectedIndex] ? input.options[input.selectedIndex].text : "") || "") : (el.innerText || "").trim().replace(/\s+/g, " ");
        if (text && !input) {
          const rg = document.createRange(); rg.selectNodeContents(el);
          const b = rg.getBoundingClientRect();
          if (b.width >= 1) { tbox = [b.left, b.top, b.right, b.bottom]; lines = new Set([...rg.getClientRects()].map((q) => Math.round(q.top))).size; }
        }
      }
      const s = getComputedStyle(el);
      const skinned = (s.backgroundColor && s.backgroundColor !== "transparent" && !/, 0\)$/.test(s.backgroundColor)) || s.backgroundImage !== "none" || parseFloat(s.borderTopWidth) > 0;
      res[m[1]] = { box: [r.left, r.top, r.right, r.bottom], tbox, text, lines, skinned, tag, leaf, font: s.fontFamily.slice(0, 30), ws: s.whiteSpace };
    }
    return res;
  }, form);
  // the whole form: the runtime scrolls an inner container, so the screenshot is the viewport made tall enough
  const h = await page.evaluate(() => Math.max(...[...document.querySelectorAll("[kwp]")].map((e) => e.getBoundingClientRect().bottom), 600));
  await page.setViewport({ width, height: Math.min(4000, Math.ceil(h) + 20) });
  await new Promise((r) => setTimeout(r, 500));
  await page.screenshot({ path: path.join(outDir, `${form}-viz-${width}.png`) });
}
await browser.close();
server.close();
console.log(JSON.stringify({ widths: out, errors }));
