// End-to-end UI walkthrough that also produces the README screenshots.
// It registers a fresh user, uploads every file in samples/, waits for processing, visits each page and saves PNGs.
// Needs the API (:8000) and the Vite dev server (:5173) running, plus a headless Chromium:
//   npm i --no-save puppeteer-core @sparticuz/chromium      (or point executablePath at any Chrome)
//   node scripts/capture_screenshots.mjs
// The final line prints any browser console errors or HTTP 4xx/5xx responses seen during the walkthrough.
import chromium from "@sparticuz/chromium";
import puppeteer from "puppeteer-core";
import fs from "node:fs";
const BASE = process.env.BASE_URL ?? "http://localhost:5173";
const ROOT = new URL("..", import.meta.url).pathname;
const OUT = `${ROOT}screenshots`;
const S = `${ROOT}samples`;
const b = await puppeteer.launch({ executablePath: await chromium.executablePath(), args: [...chromium.args, "--no-sandbox"], headless: "shell" });
const p = await b.newPage();
await p.setViewport({ width: 1440, height: 1250 });
const errors = [];
p.on("pageerror", (e) => errors.push("pageerror: " + e.message));
p.on("console", (m) => { if (m.type() === "error") errors.push("console: " + m.text()); });
p.on("response", (r) => { if (r.status() >= 400 && r.url().includes("/api/")) errors.push(`${r.status()} ${r.request().method()} ${r.url()}`); });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const shot = async (name, full = false) => { await sleep(600); await p.screenshot({ path: `${OUT}/${name}.png`, fullPage: false }); console.log("shot", name); };
const go = async (path) => { await p.goto(BASE + path, { waitUntil: "networkidle0" }); };
const clickText = async (sel, text) => { const hs = await p.$$(sel); for (const h of hs) { const t = await h.evaluate((e) => e.textContent); if (t && t.includes(text)) { await h.click(); return true; } } throw new Error("no " + text); };

await go("/login"); await shot("01-login");
await go("/register");
await p.type('input[type=email]', `demo${Date.now()}@nexalingo.example`);
const texts = await p.$$('input:not([type=email]):not([type=password])');
await texts[0].type("Demo User");
const pws = await p.$$('input[type=password]');
for (const x of pws) await x.type("Passw0rdX1");
await shot("02-register");
await p.click("form button");
await p.waitForSelector("aside", { timeout: 15000 });
await sleep(1000);
await shot("03-dashboard-empty");

await go("/upload");
await shot("04-upload-empty");
const input = await p.$("input[type=file]");
await input.uploadFile(`${S}/project_phoenix_report.pdf`, `${S}/project_phoenix_v1.docx`, `${S}/project_phoenix_v2.txt`, `${S}/invoice.txt`, `${S}/scanned_note.png`);
await sleep(1500);
await shot("05-upload-queue");
const btns = await p.$$("button");
for (const h of btns) { const t = await h.evaluate((e) => e.textContent); if (/upload/i.test(t) && !(await h.evaluate((e) => e.disabled))) { await h.click(); break; } }
for (let i = 0; i < 90; i++) { await sleep(2000); const r = await p.evaluate(async () => { const t = localStorage.getItem("nexalingo.token"); const r = await fetch("/api/documents?page_size=50", { headers: { Authorization: "Bearer " + t } }); return r.json(); }); const items = r.items ?? r.documents ?? r; if (items.length >= 5 && items.every((d) => ["processed", "failed"].includes(d.status))) { console.log(items.map((d) => d.filename + ":" + d.status).join(", ")); break; } }
await shot("06-upload-done");

await go("/documents"); await shot("07-documents");
const docs = await p.evaluate(async () => { const t = localStorage.getItem("nexalingo.token"); const r = await fetch("/api/documents?page_size=50", { headers: { Authorization: "Bearer " + t } }); const j = await r.json(); return (j.items ?? j.documents ?? j).map((d) => ({ id: d.id, n: d.filename })); });
console.log(JSON.stringify(docs));
const id = (n) => docs.find((d) => d.n.includes(n)).id;
const pdf = id("report.pdf"), v1 = id("v1.docx"), v2 = id("v2.txt");
await go(`/documents/${pdf}`); await shot("08-document-detail", true);
await go(`/summarizer?doc=${pdf}`);
await clickText("button", "Generate summary"); await sleep(3500); await shot("09-summarizer", true);
await go(`/chat?doc=${pdf}`);
for (const q of ["What is the budget of Project Phoenix?", "What is the weather in Paris tomorrow?"]) {
  await p.type('input[aria-label="Your question"]', q); await p.keyboard.press("Enter"); await sleep(3500);
}
const srcBtn = await p.$('button[aria-expanded]'); if (srcBtn) await srcBtn.click();
await shot("10-chat");
await go("/search"); await p.type('input[aria-label="Search query"]', "who must review the security audit"); await p.keyboard.press("Enter"); await sleep(2500); await shot("11-search", true);
await go("/compare");
const sels = await p.$$("select");
await sels[0].select(String(v1).length ? String(v1) : ""); await sels[1].select(String(v2));
await clickText("button", "Compare"); await sleep(2500); await shot("12-comparison", true);
await go(`/extraction?doc=${pdf}`); await sleep(1500); await shot("13-extraction-entities", true);
await clickText("button", "Action items"); await sleep(1500); await shot("14-extraction-actions", true);
await clickText("button", "Classification"); await sleep(1500); await shot("15-extraction-classification");
await go("/analytics"); await sleep(1500); await shot("16-insights", true);
await go("/reports");
const rs = await p.$$("select"); await rs[0].select(String(pdf));
await clickText("button", "Generate & download"); await sleep(3000); await shot("17-reports");
await go("/settings"); await sleep(1000); await shot("18-settings", true);
await go("/"); await sleep(1500); await shot("19-dashboard");
// dark mode
await p.evaluate(() => { localStorage.setItem("nexalingo.theme", "dark"); });
await go("/"); await shot("20-dashboard-dark");
await go(`/chat?doc=${pdf}`); await shot("21-chat-dark");
await go("/documents"); await shot("22-documents-dark");
// mobile
await p.evaluate(() => { localStorage.setItem("nexalingo.theme", "light"); });
await p.setViewport({ width: 390, height: 844, isMobile: true });
await go("/"); await shot("23-mobile-dashboard");
console.log("ERRORS", JSON.stringify(errors, null, 1));
await b.close();
