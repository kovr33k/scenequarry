// A real capture of a public page: its text blocks with their places and, for a clip, its picture.
// node capture.mjs JOB.json  ->  one JSON line. The page runs without scripts unless the job says otherwise.
import {spawn} from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import process from "node:process";

const job = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const profile = fs.mkdtempSync(path.join(os.tmpdir(), "gb-capture-"));
// The browser keeps its sandbox: unlike a scene, the page is somebody else's.
const flags = ["--headless", "--remote-debugging-port=0", "--user-data-dir=" + profile, "--hide-scrollbars", "--mute-audio",
  "--no-first-run", "--disable-extensions", "--disable-background-networking", "--force-color-profile=srgb"];
const browser = spawn(job.browser, [...flags, "about:blank"], {stdio: ["ignore", "ignore", "pipe"]});

function endpoint() {
  return new Promise((resolve, reject) => {
    let text = "";
    browser.stderr.on("data", (chunk) => {
      text += chunk;
      const found = /DevTools listening on (ws:\S+)/.exec(text);
      if (found) resolve(found[1]);
    });
    browser.on("error", reject);
    browser.on("exit", () => reject(new Error("The capture browser stopped: " + text.slice(-400))));
  });
}

function connect(url) {
  const socket = new WebSocket(url);
  const waiting = new Map();
  const listeners = [];
  let last = 0;
  socket.onmessage = ({data}) => {
    const message = JSON.parse(data);
    if (message.id && waiting.has(message.id)) {
      const {resolve, reject} = waiting.get(message.id);
      waiting.delete(message.id);
      if (message.error) reject(new Error(message.error.message)); else resolve(message.result);
    } else listeners.forEach((listen) => listen(message));
  };
  const send = (method, params = {}, sessionId = undefined) => new Promise((resolve, reject) => {
    last += 1;
    waiting.set(last, {resolve, reject});
    socket.send(JSON.stringify({id: last, method, params, sessionId}));
  });
  return new Promise((resolve, reject) => {
    socket.onopen = () => resolve({send, listen: (one) => listeners.push(one)});
    socket.onerror = () => reject(new Error("The capture browser did not answer."));
  });
}

// Runs inside the page. Overlays that follow the reader are not part of the document.
function settle() {
  for (const element of document.querySelectorAll("body *")) {
    const position = getComputedStyle(element).position;
    if (position === "fixed") element.style.setProperty("display", "none", "important");
    if (position === "sticky") element.style.setProperty("position", "static", "important");
  }
}

// Runs inside the page. A layout of fixed width does not fit the narrow window: it gives way, as on a phone.
function narrow() {
  const width = innerWidth;
  if (document.documentElement.scrollWidth <= width * 1.1) return;
  const wide = [...document.querySelectorAll("body, body *")].filter((e) => e.getBoundingClientRect().width > width - 20);
  const look = {width: "auto", "min-width": "0", "max-width": "100%", float: "none", "margin-left": "0", "margin-right": "0"};
  for (const element of wide) for (const [name, value] of Object.entries(look)) element.style.setProperty(name, value, "important");
}

// Runs inside the page: every visible block of text with its words, its type and the paper under it.
function read(textSelector, shapeSelectors) {
  const root = textSelector ? document.querySelector(textSelector) : document.body;
  if (!root) return null;
  const paper = (element) => {
    for (let e = element; e; e = e.parentElement) {
      const colour = getComputedStyle(e).backgroundColor;
      if (!/^rgba\(.*, 0\)$|^transparent$/.test(colour)) return colour;
    }
    return "rgb(255, 255, 255)";
  };
  const holder = (node) => {
    let e = node.parentElement;
    while (e && e !== document.body && /^(inline|contents)/.test(getComputedStyle(e).display)) e = e.parentElement;
    return e;
  };
  const blocks = new Map();
  // A menu that waits off the screen has a place too, but the reader sees something else there.
  const seen = (element, box) => {
    scrollTo(0, box.y + scrollY - 400);
    const now = element.getBoundingClientRect(), hit = document.elementFromPoint(now.x + Math.min(now.width / 2, 40), now.y + Math.min(now.height / 2, 8));
    return Boolean(hit) && (element.contains(hit) || hit.contains(element));
  };
  const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
  let broken = false;
  for (let node = walk.nextNode(); node; node = walk.nextNode()) {
    if (node.nodeType !== Node.TEXT_NODE) { broken ||= node.tagName === "BR"; continue; }
    if (!node.data.trim() || /^(SCRIPT|STYLE|NOSCRIPT|TEXTAREA|OPTION)$/.test(node.parentElement.tagName)) continue;
    const look = getComputedStyle(node.parentElement);
    if (look.visibility !== "visible" || +look.opacity === 0) continue;
    const element = holder(node);
    for (const found of node.data.matchAll(/\S+/g)) {
      const range = document.createRange();
      range.setStart(node, found.index);
      range.setEnd(node, found.index + found[0].length);
      const box = range.getClientRects()[0];
      if (!box || box.width < 1 || box.height < 4) continue;
      if (!blocks.has(element)) blocks.set(element, {looks: new Map(), words: []});
      // A paragraph is set in the type of most of its words, not of a bold name at its start.
      const looks = blocks.get(element).looks, type = [look.fontSize, look.fontWeight, look.color].join();
      looks.set(type, {look, size: (looks.get(type)?.size || 0) + found[0].length});
      blocks.get(element).words.push([found[0], box.x + scrollX, box.y + scrollY, box.width, box.height].map((v) => typeof v === "number" ? +v.toFixed(2) : v).concat(broken));
      broken = false;
    }
  }
  const out = [];
  for (const [element, {looks, words}] of blocks) {
    const {look} = [...looks.values()].reduce((a, b) => b.size > a.size ? b : a);
    if (!seen(element, element.getBoundingClientRect())) continue;
    const size = parseFloat(look.fontSize);
    out.push({size, line: parseFloat(look.lineHeight) || size * 1.25, weight: +look.fontWeight || 400, color: look.color, paper: paper(element), post: element.closest("[data-post]")?.dataset.post || "", words});
  }
  scrollTo(0, 0);
  const meta = (...names) => names.map((n) => document.querySelector(`meta[property="${n}"],meta[name="${n}"]`)?.content).find(Boolean) || "";
  const rect = (element) => { const b = element.getBoundingClientRect(); return {x: b.x + scrollX, y: b.y + scrollY, w: b.width, h: b.height}; };
  const shapes = shapeSelectors.map((s) => document.querySelector(s)).filter(Boolean).map(rect);
  return {blocks: out.sort((a, b) => a.words[0][2] - b.words[0][2] || a.words[0][1] - b.words[0][1]), shapes, title: meta("og:title") || document.title, site: meta("og:site_name"), language: document.documentElement.lang,
    date: document.querySelector("time[datetime]")?.dateTime || meta("article:published_time", "date", "dc.date", "pubdate"), width: innerWidth,
    height: Math.max(document.documentElement.scrollHeight, document.body.scrollHeight), paper: paper(document.body)};
}

async function capture() {
  const {send, listen} = await connect(await endpoint());
  const {targetId} = await send("Target.createTarget", {url: "about:blank"});
  const {sessionId} = await send("Target.attachToTarget", {targetId, flatten: true});
  const page = (method, params) => send(method, params, sessionId);
  let status = 0, loaded;
  const done = new Promise((resolve) => { loaded = resolve; });
  listen((message) => {
    if (message.sessionId !== sessionId) return;
    if (message.method === "Page.loadEventFired") loaded();
    if (message.method === "Network.responseReceived" && message.params.type === "Document" && message.params.frameId === targetId) status = message.params.response.status;
  });
  await page("Page.enable");
  await page("Network.enable");
  await page("Emulation.setDeviceMetricsOverride", {width: job.width, height: 1000, deviceScaleFactor: job.scale, mobile: false});
  if (!job.scripts) await page("Emulation.setScriptExecutionDisabled", {value: true});
  const {errorText} = await page("Page.navigate", {url: job.url});
  if (errorText) throw new Error("The page did not open: " + errorText);
  await Promise.race([done, new Promise((resolve) => setTimeout(resolve, 25000))]);
  await new Promise((resolve) => setTimeout(resolve, job.scripts ? 3500 : 900));
  const run = async (source) => {
    const {result, exceptionDetails} = await page("Runtime.evaluate", {expression: source, returnByValue: true});
    if (exceptionDetails) throw new Error("The page could not be read: " + (exceptionDetails.exception?.description || exceptionDetails.text).slice(0, 300));
    return result.value;
  };
  await run(`(${settle})()`);
  await run(`(${narrow})()`);
  const found = await run(`(${read})(${JSON.stringify(job.text || null)}, ${JSON.stringify(job.shapes || [])})`);
  for (const [index, clip] of (job.clips || []).entries()) {
    const {data} = await page("Page.captureScreenshot", {format: "png", captureBeyondViewport: true, clip: {x: clip.x, y: clip.y, width: clip.w, height: clip.h, scale: 1}});
    fs.writeFileSync(job.files[index], Buffer.from(data, "base64"));
  }
  return {status, url: await run("location.href"), ...(found || {blocks: [], shapes: []})};
}

let failed = null;
const limit = setTimeout(() => { failed = "The page did not answer in time."; browser.kill(); }, job.timeout_ms || 60000);
try {
  const answer = await capture();
  fs.writeFileSync(job.answer, JSON.stringify(answer));
} catch (error) {
  console.error(failed || String(error.message || error));
  process.exitCode = 1;
} finally {
  clearTimeout(limit);
  browser.removeAllListeners("exit");
  const gone = new Promise((resolve) => browser.on("exit", resolve));
  browser.kill();
  await Promise.race([gone, new Promise((resolve) => setTimeout(resolve, 3000))]);
  try { fs.rmSync(profile, {recursive: true, force: true, maxRetries: 5, retryDelay: 200}); } catch { /* the system clears its temporary folder */ }
  process.exit(process.exitCode ?? 0);
}
