// node shot.mjs <page.html> <out.png> <width> <height>: a picture of a local page at exactly that size (drawframe.py)
import { pathToFileURL } from "node:url";
import { chromePath, puppeteer } from "../paths.mjs";
const [page, out, w, h, scale = "1"] = process.argv.slice(2);
const browser = await (await puppeteer()).launch({ executablePath: chromePath(), headless: true,
  args: ["--allow-file-access-from-files"] });
try {
  const tab = await browser.newPage();
  await tab.setViewport({ width: Number(w), height: Number(h), deviceScaleFactor: Number(scale) || 1 });
  await tab.goto(pathToFileURL(page).href, { waitUntil: "load" });
  await tab.evaluate(() => document.fonts.ready);
  await tab.screenshot({ path: out, omitBackground: true });     // transparent where nothing is drawn
} finally {
  await browser.close();
}
