// Where Saywright's companions are, for its Node scripts (deps.py is the Python side): viz2react next to this folder on
// the machine it is developed on, else bundled in lib/viz2react; and a Chromium browser for headless renders.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));

export function dep(name) {
  for (const folder of [path.join(here, "..", name), path.join(here, "lib", name)]) {
    if (fs.existsSync(folder) && fs.statSync(folder).isDirectory()) return folder;
  }
  throw new Error(`Saywright cannot find ${name} (beside it or in lib/). Run setup.ps1, or clone the full repo.`);
}

export const VIZ2REACT = dep("viz2react");

// Chrome where Windows installs it (machine-wide or per user), else Edge, which every Windows has (also Chromium).
// SAYWRIGHT_CHROME points at another one.
export function chromePath() {
  const pf = process.env.ProgramFiles || "C:/Program Files", pf86 = process.env["ProgramFiles(x86)"] || "C:/Program Files (x86)";
  const local = process.env.LOCALAPPDATA || "";
  const options = [process.env.SAYWRIGHT_CHROME,
    path.join(pf, "Google/Chrome/Application/chrome.exe"), path.join(pf86, "Google/Chrome/Application/chrome.exe"),
    local && path.join(local, "Google/Chrome/Application/chrome.exe"),
    path.join(pf86, "Microsoft/Edge/Application/msedge.exe"), path.join(pf, "Microsoft/Edge/Application/msedge.exe")];
  const found = options.find((p) => p && fs.existsSync(p));
  if (!found) throw new Error("No Chrome or Edge found. Install Chrome, or set SAYWRIGHT_CHROME to a Chromium browser's exe.");
  return found;
}

// puppeteer-core from viz2react's node_modules (installed by setup.ps1)
export async function puppeteer() {
  const p = path.join(VIZ2REACT, "node_modules", "puppeteer-core", "lib", "esm", "puppeteer", "puppeteer-core.js");
  return (await import(pathToFileURL(p).href)).default;
}
