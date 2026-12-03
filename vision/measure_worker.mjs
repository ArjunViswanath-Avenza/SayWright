// One Chrome kept open for the backend's measuring: widget boxes (boxes.mjs) and the quality check (check.mjs).
// Starting Chrome was ~1.8 s of every 2.3 s measurement, and a Figma build's fit and checks make 15-25 of them.
//   stdin, one JSON per line: {"id", "op": "boxes", "app", "form", "widths": [..]}
//                             {"id", "op": "check", "app", "form", "out", "widths"?: [..]}
//   stdout: {"ready": true} once, then {"id", "ok": true, "result"} or {"id", "ok": false, "error"} per request
import readline from "node:readline";
import { launch, boxes } from "./boxes.mjs";
import { check } from "./check.mjs";

let browser = null, page = null;

async function fresh() {
  if (browser) await browser.close().catch(() => {});
  browser = await launch();
  page = await browser.newPage();
  await page.setCacheEnabled(false);      // the canvas bundle is rewritten between requests
}

async function handle(req) {
  if (!page || page.isClosed() || !browser.connected) await fresh();
  if (req.op === "boxes") return boxes(page, req.app, req.form, req.widths);
  if (req.op === "check") return check(page, req.app, req.form, req.out, req.widths || undefined);
  throw new Error(`unknown op ${req.op}`);
}

await fresh();
process.stdout.write(JSON.stringify({ ready: true }) + "\n");
const rl = readline.createInterface({ input: process.stdin });
let queue = Promise.resolve();
rl.on("line", (line) => {
  queue = queue.then(async () => {
    let req = {};
    try {
      req = JSON.parse(line);
      let result;
      try {
        result = await handle(req);
      } catch (e) {        // a crashed page or browser: once more in a new one
        await fresh();
        result = await handle(req);
      }
      process.stdout.write(JSON.stringify({ id: req.id, ok: true, result }) + "\n");
    } catch (e) {
      process.stdout.write(JSON.stringify({ id: req.id, ok: false, error: String((e && e.stack) || e) }) + "\n");
    }
  });
});
rl.on("close", async () => { await queue; if (browser) await browser.close().catch(() => {}); process.exit(0); });
