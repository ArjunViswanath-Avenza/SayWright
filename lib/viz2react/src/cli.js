// Usage: node src/cli.js <Visualizer project> <out dir> [--forms frmLogin,frmX] [--channel desktop] [--base-font 16] [--locale en_US]
import { convert } from "./convert.js";
const [project, outDir, ...rest] = process.argv.slice(2);
const opt = (k, d) => { const i = rest.indexOf("--" + k); return i >= 0 ? rest[i + 1] : d; };
const report = await convert({
  project, outDir, channel: opt("channel", "desktop"), baseFont: opt("base-font") ? +opt("base-font") : null,
  forms: opt("forms") ? opt("forms").split(",") : null, locale: opt("locale", "en_US"),
});
console.log(JSON.stringify({ ...report, forms: report.forms.map((f) => `${f.form} (${f.widgets} widgets${f.controller ? "" : ", no controller"})`) }, null, 1));
