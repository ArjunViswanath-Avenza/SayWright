// Boxes of every shown widget of a form, at given widths, for fit.py.
//   node vision/boxes.mjs <viz2react app dir> <form> <widths, e.g. 768,390>
// Prints {width: {id: {box: [x0,y0,x1,y1], tbox: text extent or null, text, skinned, lines}}}
// Also a module: boxes(page, ...) for measure_worker.mjs, which keeps one Chrome open (starting Chrome was most of each call).
import path from "node:path";
import { pathToFileURL, fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));

export async function launch() {
  const { default: puppeteer } = await import(pathToFileURL(path.join(here, "..", "..", "viz2react", "node_modules", "puppeteer-core", "lib", "esm", "puppeteer", "puppeteer-core.js")).href);
  return puppeteer.launch({ executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe", headless: true, args: ["--allow-file-access-from-files"] });
}

// the form has drawn: its widgets are there, its fonts loaded, two frames painted. A fixed 600 ms wait was most of a
// measurement once Chrome stayed open. MEASURE_WAIT=fixed keeps the old wait (for comparing).
export async function settle(page) {
  if (process.env.MEASURE_WAIT === "fixed") return new Promise((r) => setTimeout(r, 600));
  await page.waitForSelector("[data-viz]", { timeout: 5000 }).catch(() => {});
  await page.evaluate(() => document.fonts.ready.then(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))));
  await new Promise((r) => setTimeout(r, 60));
}

export async function boxes(page, appDir, form, widths) {
const out = {};
for (const width of widths) {
  await page.setViewport({ width, height: 1600 });
  await page.goto("about:blank");
  await page.goto(pathToFileURL(path.join(path.resolve(appDir), "index.html")).href + "#/" + form, { waitUntil: "load" });
  await settle(page);
  out[width] = await page.evaluate(() => {
    const shown = (el) => { for (let e = el; e && e.nodeType === 1; e = e.parentElement) { const s = getComputedStyle(e); if (s.display === "none" || s.visibility === "hidden" || +s.opacity === 0) return false; } return true; };
    const res = {};
    for (const el of document.querySelectorAll("[data-viz]")) {
      if (!shown(el)) continue;
      const r = el.getBoundingClientRect();
      if (r.width < 1 || r.height < 1) continue;
      const tag = el.tagName.toLowerCase(), leaf = !el.querySelector("[data-viz]"), s = getComputedStyle(el);
      let text = "", tbox = null, lines = 0;
      if (leaf) {
        text = tag === "input" ? (el.value || el.placeholder || "") : (el.innerText || "").trim().replace(/\s+/g, " ");
        if (text && tag !== "input" && tag !== "textarea") {
          const rg = document.createRange(); rg.selectNodeContents(el);
          const rects = [...rg.getClientRects()], b = rg.getBoundingClientRect();
          tbox = [b.left, b.top + scrollY, b.right, b.bottom + scrollY];
          lines = new Set(rects.map((q) => Math.round(q.top))).size;
          if (b.width < 1 || b.height < 1) tbox = null;
        }
        if ((tag === "select" || tag === "input") && text) {
          // a dropdown's chosen value and a text box's words have no text range (a dropdown measured 0,0,0,0 and the fit
          // moved dropdowns ~1000 px; a text box measured as its whole box): where the browser draws them, after the left
          // padding, centred, as wide as the words
          const fs = parseFloat(s.fontSize) || 14, pl = parseFloat(s.paddingLeft) || 0, cy = (r.top + r.bottom) / 2 + scrollY;
          const c = (window.__m = window.__m || document.createElement("canvas").getContext("2d"));
          c.font = s.font || `${fs}px ${s.fontFamily}`;
          if (tag === "select" && el.options[el.selectedIndex]) text = el.options[el.selectedIndex].text;
          const w = Math.min(c.measureText(text).width, r.width - pl);
          tbox = [r.left + pl, cy - fs * 0.6, r.left + pl + w, cy + fs * 0.6];
          lines = 1;
        }
      }
      const skinned = (s.backgroundColor && s.backgroundColor !== "transparent" && !/, 0\)$/.test(s.backgroundColor)) || s.backgroundImage !== "none" || parseFloat(s.borderTopWidth) > 0;
      res[el.getAttribute("data-viz")] = { box: [r.left, r.top + scrollY, r.right, r.bottom + scrollY], tbox, text, lines, skinned, tag, leaf };
    }
    return res;
  });
}
return out;
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const [appDir, form, widthsArg] = process.argv.slice(2);
  const browser = await launch();
  const out = await boxes(await browser.newPage(), appDir, form, widthsArg.split(",").map(Number));
  await browser.close();
  console.log(JSON.stringify(out));
}
