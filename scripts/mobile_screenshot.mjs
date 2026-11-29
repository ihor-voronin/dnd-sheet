// A phone-sized screenshot of a page (390 px wide, 3x pixels, touch) through Chrome DevTools.
//
//   node scripts/mobile_screenshot.mjs <url> <out.png> [height] [scrollY]
//
// Plain `chrome --headless --screenshot` can't do this: headless windows have a minimum width,
// so a 390 px page comes out cropped. CHROME overrides the Chrome path (default: Windows).
// branding/sheet-mobile.png came from the demo character in a local build with
// DNDSHEET_AUTH=off and a throwaway DNDSHEET_DATA_DIR, cropped to the sheet card.
import { spawn } from "node:child_process";
import { writeFileSync } from "node:fs";
const [url, out, height = "844", scrollY = "0"] = process.argv.slice(2);
const chrome = spawn(process.env.CHROME ?? "C:/Program Files/Google/Chrome/Application/chrome.exe", [
  "--headless=new", "--disable-gpu", "--remote-debugging-port=9333", "--hide-scrollbars",
  `--user-data-dir=${process.cwd()}/.tmp/mobile-screenshot-chrome`, "about:blank",
], { stdio: "ignore" });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let ws;
for (let i = 0; i < 50; i++) {
  try {
    const list = await (await fetch("http://127.0.0.1:9333/json/list")).json();
    const page = list.find((t) => t.type === "page");
    if (page) { ws = new WebSocket(page.webSocketDebuggerUrl); break; }
  } catch {}
  await sleep(200);
}
await new Promise((r) => ws.addEventListener("open", r));
let id = 0; const pending = new Map();
ws.addEventListener("message", (e) => { const m = JSON.parse(e.data); if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); } });
const send = (method, params = {}) => new Promise((r) => { const n = ++id; pending.set(n, r); ws.send(JSON.stringify({ id: n, method, params })); });
await send("Emulation.setDeviceMetricsOverride", { width: 390, height: Number(height), deviceScaleFactor: 3, mobile: true });
await send("Emulation.setTouchEmulationEnabled", { enabled: true });
await send("Page.enable");
await send("Page.navigate", { url });
await sleep(6000);
if (Number(scrollY)) { await send("Runtime.evaluate", { expression: `window.scrollTo(0, ${scrollY})` }); await sleep(800); }
const shot = await send("Page.captureScreenshot", { format: "png" });
writeFileSync(out, Buffer.from(shot.result.data, "base64"));
console.log("ok", out);
ws.close(); chrome.kill();
process.exit(0);
