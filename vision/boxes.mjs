// Boxes of every shown widget of a form, at given widths, for fit.py.
//   node vision/boxes.mjs <viz2react app dir> <form> <widths, e.g. 768,390>
// Prints {width: {id: {box: [x0,y0,x1,y1], tbox: text extent or null, text, skinned, lines}}}
import path from "node:path";
import { pathToFileURL } from "node:url";

const here = path.dirname(new URL(import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1"));
const { default: puppeteer } = await import(pathToFileURL(path.join(here, "..", "..", "viz2react", "node_modules", "puppeteer-core", "lib", "esm", "puppeteer", "puppeteer-core.js")).href);
const [appDir, form, widthsArg] = process.argv.slice(2);
const browser = await puppeteer.launch({ executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe", headless: true, args: ["--allow-file-access-from-files"] });
const page = await browser.newPage();
const out = {};
for (const width of widthsArg.split(",").map(Number)) {
  await page.setViewport({ width, height: 1600 });
  await page.goto("about:blank");
  await page.goto(pathToFileURL(path.join(path.resolve(appDir), "index.html")).href + "#/" + form, { waitUntil: "load" });
  await new Promise((r) => setTimeout(r, 600));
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
        }
      }
      const skinned = (s.backgroundColor && s.backgroundColor !== "transparent" && !/, 0\)$/.test(s.backgroundColor)) || s.backgroundImage !== "none" || parseFloat(s.borderTopWidth) > 0;
      res[el.getAttribute("data-viz")] = { box: [r.left, r.top + scrollY, r.right, r.bottom + scrollY], tbox, text, lines, skinned, tag, leaf };
    }
    return res;
  });
}
await browser.close();
console.log(JSON.stringify(out));
