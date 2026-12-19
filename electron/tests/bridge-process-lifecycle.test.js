const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const test = require("node:test");
const { once } = require("node:events");

const { createBridgeController } = require("../bridge-process");

const projectRoot = path.resolve(__dirname, "..", "..");

function createTestRoot(t) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "shuying-bridge-lifecycle-"));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  return root;
}

test("bridge spawn errors reject readiness instead of crashing Node", async t => {
  const root = createTestRoot(t);
  const labels = [];
  let resolveClose;
  const closed = new Promise(resolve => {
    resolveClose = resolve;
  });
  const controller = createBridgeController({
    rootDir: projectRoot,
    pythonCommand: path.join(root, "missing-python.exe"),
    port: 0,
    dataDir: path.join(root, "data"),
    onLog(label) {
      labels.push(label);
      if (label === "close") resolveClose();
    },
  });

  await assert.rejects(
    controller.waitForReady(2_000),
    /Python bridge process error \(ENOENT\)/,
  );
  await Promise.race([
    closed,
    new Promise((_, reject) => setTimeout(() => reject(new Error("bridge close event timed out")), 1_000)),
  ]);

  assert(labels.includes("error"));
  assert(labels.includes("close"));
});

test("bridge lifecycle records spawn, exit, and close separately", async t => {
  const root = createTestRoot(t);
  const bridgeScript = path.join(root, "exit-bridge.js");
  fs.writeFileSync(bridgeScript, "setTimeout(() => process.exit(7), 25);\n", "utf8");
  const labels = [];
  const controller = createBridgeController({
    rootDir: projectRoot,
    bridgeScript,
    pythonCommand: process.execPath,
    port: 0,
    dataDir: path.join(root, "data"),
    onLog(label) {
      labels.push(label);
    },
  });

  const child = controller.start();
  const [code] = await once(child, "close");

  assert.equal(code, 7);
  assert(labels.includes("spawn"));
  assert(labels.includes("exit"));
  assert(labels.includes("close"));
  assert(!labels.includes("error"));
});

test("bridge stop terminates the full process tree on Windows", async t => {
  if (process.platform !== "win32") t.skip("Windows process-tree contract");
  const root = createTestRoot(t);
  const pidFile = path.join(root, "pids.json");
  const bridgeScript = path.join(root, "tree-bridge.js");
  fs.writeFileSync(
    bridgeScript,
    [
      "const fs = require('node:fs');",
      "const { spawn } = require('node:child_process');",
      `const child = spawn(process.execPath, ['-e', 'setInterval(() => {}, 1000)'], {stdio: 'ignore'});`,
      `fs.writeFileSync(${JSON.stringify(pidFile)}, JSON.stringify({parent: process.pid, child: child.pid}));`,
      "setInterval(() => {}, 1000);",
      "",
    ].join("\n"),
    "utf8",
  );
  const controller = createBridgeController({
    rootDir: projectRoot,
    bridgeScript,
    pythonCommand: process.execPath,
    port: 0,
    dataDir: path.join(root, "data"),
  });

  controller.start();
  for (let attempt = 0; attempt < 20 && !fs.existsSync(pidFile); attempt += 1) {
    await new Promise(resolve => setTimeout(resolve, 25));
  }
  assert(fs.existsSync(pidFile), "tree bridge did not publish child pid");
  const pids = JSON.parse(fs.readFileSync(pidFile, "utf8"));
  await controller.stop();
  for (const pid of [pids.parent, pids.child]) {
    assert.throws(() => process.kill(pid, 0), /ESRCH|EINVAL|EPERM/);
  }
});
