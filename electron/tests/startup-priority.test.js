const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");

const source = fs.readFileSync(path.resolve(__dirname, "..", "main.js"), "utf8");

test("hybrid GPU preference is requested before Electron startup", () => {
  const gpuPreference = source.indexOf('app.commandLine.appendSwitch("force_high_performance_gpu")');
  const ready = source.indexOf("app.whenReady().then(() => {");

  assert(gpuPreference >= 0 && gpuPreference < ready);
});

test("canvas startup is sequenced after Bridge readiness without weakening renderer readiness", () => {
  const startup = source.slice(source.indexOf("app.whenReady().then(() => {"));
  const bridgeStart = startup.indexOf("startBridge()");
  const bridgeReady = startup.indexOf('recordStartupMilestone("bridgeReady")');
  const canvasStart = startup.indexOf("void startMagineCanvasServer()", bridgeStart);

  assert(bridgeStart >= 0 && bridgeReady > bridgeStart);
  assert(canvasStart > bridgeReady, "canvas must not compete with the critical Bridge startup path");
  assert.match(source, /executeJavaScript\(RENDERER_STARTUP_READY_SCRIPT, true\)/);
  assert.match(source, /recordStartupMilestone\("rendererOperable"\)/);
  assert.match(source, /canvasMode: "standalone"/);
  assert.doesNotMatch(startup.slice(0, bridgeStart), /startMagineCanvasServer\(\)/);
});
