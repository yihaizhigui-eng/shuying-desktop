const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");

const root = path.resolve(__dirname, "..", "..");
const read = relative => fs.readFileSync(path.join(root, relative), "utf8");

function section(source, startText, endText) {
  const start = source.indexOf(startText);
  assert.ok(start >= 0, `missing source section: ${startText}`);
  const end = source.indexOf(endText, start + startText.length);
  return end >= 0 ? source.slice(start, end) : source.slice(start);
}

test("model generation callers do not impose fixed renderer deadlines", () => {
  const ui = read("ui/app.js");
  for (const startText of [
    "async function inferRewriteTitleForImportedText(",
    "async function inferSelectedTitleForImportedText(",
    "async function inferMergeTitleForImportedText(",
  ]) {
    const titleSection = section(ui, startText, "function ");
    assert.match(titleSection, /request\("\/rewrite\/infer-title"[\s\S]*?timeoutMs:\s*0/);
    assert.doesNotMatch(titleSection, /timeoutMs:\s*(?:45000|90000|300000)/);
  }
  const canvasChat = section(ui, "async function sendShuyingCanvasAgentChat(", "async function sendShuyingCanvasAgentTurn(");
  const canvasTurn = section(ui, "async function sendShuyingCanvasAgentTurn(", "async function cancelShuyingCanvasAgentRequest(");
  const punctuation = section(ui, "async function punctuateVoiceCloneScript(", "function resetVoiceCloneControls(");
  for (const source of [canvasChat, canvasTurn, punctuation]) {
    assert.match(source, /timeoutMs:\s*0/);
    assert.doesNotMatch(source, /timeoutMs:\s*(?:300000|90000)/);
  }
  const main = read("electron/main.js");
  assert.match(main, /\/rewrite\/dialog-modify\(\?:\\\?|\$\)\/,\s*timeoutMs:\s*0/);
});

test("Canvas prewarm waits for the main-process readiness signal", () => {
  const ui = read("ui/app.js");
  const preload = read("electron/preload.js");
  const main = read("electron/main.js");
  assert.match(preload, /function magineCanvasReady\(\)[\s\S]*ipcRenderer\.invoke\("shuying:magine-canvas-ready"\)/);
  assert.match(preload, /function onMagineCanvasReady\(callback\)[\s\S]*ipcRenderer\.on\("shuying:magine-canvas-ready"/);
  assert.match(preload, /magineCanvasReady,\s*onMagineCanvasReady,/);
  assert.match(main, /const MAGINE_CANVAS_READY_CHANNEL = "shuying:magine-canvas-ready"/);
  assert.match(main, /ipcMain\.handle\(MAGINE_CANVAS_READY_CHANNEL,[\s\S]*waitForMagineCanvasReady/);
  assert.match(main, /publishMagineCanvasReady\("ready"\)/);

  const prewarm = section(ui, "async function prewarmMagineCanvasFrame(", "function currentMagineCanvasContentRect(");
  assert.ok(prewarm.indexOf("waitForMagineCanvasReadiness()") < prewarm.indexOf("window.fetch(magineCanvasHealthUrl()"));
  const reachable = section(ui, "async function refreshMagineCanvasFrameWhenReachable(", "function ensureMagineCanvasFrame(");
  assert.ok(reachable.indexOf("waitForMagineCanvasReadiness()") < reachable.indexOf("window.fetch(magineCanvasHealthUrl()"));
  assert.match(ui, /ensureMagineCanvasFrame\(\{ deferUntilReady: true \}\)/);
});

test("Canvas startup remains after the critical Bridge startup path", () => {
  const main = read("electron/main.js");
  const startup = main.slice(main.indexOf("app.whenReady().then(() => {"));
  const bridgeReady = startup.indexOf('recordStartupMilestone("bridgeReady")');
  const canvasStart = startup.indexOf("void startMagineCanvasServer()", startup.indexOf("startBridge()"));
  assert.ok(bridgeReady >= 0 && canvasStart > bridgeReady);
});
