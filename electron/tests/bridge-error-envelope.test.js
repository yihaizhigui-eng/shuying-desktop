const assert = require("node:assert/strict");
const fs = require("node:fs");
const http = require("node:http");
const os = require("node:os");
const path = require("node:path");
const test = require("node:test");

const { createBridgeController } = require("../bridge-process");

const root = path.resolve(__dirname, "..", "..");
const read = relative => fs.readFileSync(path.join(root, relative), "utf8");

function section(source, startMarker, endMarker) {
  const start = source.indexOf(startMarker);
  const end = source.indexOf(endMarker, start + startMarker.length);
  assert.ok(start >= 0, `missing section start: ${startMarker}`);
  assert.ok(end > start, `missing section end: ${endMarker}`);
  return source.slice(start, end);
}

test("stream bridge errors preserve semantic code and payload across Electron boundaries", () => {
  const main = read("electron/main.js");
  const preload = read("electron/preload.js");
  const bridgeProcess = read("electron/bridge-process.js");
  const streamHandler = section(
    main,
    'ipcMain.handle("shuying:bridge-request-stream"',
    'ipcMain.handle("shuying:select-files"',
  );

  assert.match(
    streamHandler,
    /const detail = serializeBridgeError\(error, route\)[\s\S]*?code:\s*detail\.code,[\s\S]*?payload:\s*detail\.payload,[\s\S]*?feedbackCode:/,
  );
  assert.match(
    preload,
    /payload\.type === "error"[\s\S]*?error\.code = String\(payload\.code \|\| ""\)[\s\S]*?error\.payload = payload\.payload \?\? null[\s\S]*?error\.feedbackCode/,
  );
  assert.match(
    preload,
    /const detail = result && result\.error \? result\.error : \{\}[\s\S]*?error\.code = String\(detail\.code \|\| ""\)[\s\S]*?error\.payload = detail\.payload \?\? null[\s\S]*?error\.feedbackCode/,
  );
  assert.match(
    bridgeProcess,
    /const emit = line =>[\s\S]*?lastEvent = event;[\s\S]*?response\.statusCode >= 200[\s\S]*?response\.statusCode < 300[\s\S]*?typeof onEvent === "function"[\s\S]*?onEvent\(event\)[\s\S]*?if \(response\.statusCode < 200 \|\| response\.statusCode >= 300\)[\s\S]*?error\.payload = lastEvent/,
  );
});

test("task creation rejects a response without an id and reports a missing stream API", () => {
  const source = read("ui/app.js");
  const createTask = section(source, "function createBridgeTask(payload)", "function toastSignature");
  const streamTask = section(source, "function streamBridgeScriptTask(taskId, scope)", "function pollCompletedScriptAudit");

  assert.match(createTask, /\.then\(task => \{[\s\S]*?Array\.isArray\(task\)[\s\S]*?!taskId/);
  assert.match(createTask, /error\.code = "task_id_missing"[\s\S]*?throw error/);
  assert.match(
    streamTask,
    /const reconcileStreamFailure = \(error, options = \{\}\)[\s\S]*?showToast\(options\.title \|\| "任务流连接失败", copy, "circle-alert", \{ preserveCopy: true \}\)/,
  );
  assert.match(
    streamTask,
    /typeof window\.shuying\?\.requestStream !== "function"[\s\S]*?bridge_request_stream_unavailable[\s\S]*?reconcileStreamFailure\(capabilityError,[\s\S]*?当前客户端缺少实时任务流接口/,
  );
  assert.match(
    streamTask,
    /const responseTaskId = String\(response\?\.id \?\? ""\)\.trim\(\)[\s\S]*?responseTaskId !== taskId[\s\S]*?!bridgeTaskIsTerminal\(response\)[\s\S]*?bridge_stream_terminal_missing[\s\S]*?throw protocolError/,
  );
});

test("task reconciliation never reuses readiness after the bridge child exits", () => {
  const main = read("electron/main.js");
  const bridgeStart = section(main, "async function startBridge()", "let startupWarningsShown");

  assert.match(
    bridgeStart,
    /const controller = getBridgeController\(\);[\s\S]*?if \(!bridgeIsRunning\(\)\) bridgeReadyPromise = null;/,
  );
  assert.match(
    bridgeStart,
    /let readinessPromise;[\s\S]*?readinessPromise = controller[\s\S]*?if \(bridgeReadyPromise === readinessPromise\) bridgeReadyPromise = null;/,
  );
  assert.match(
    main,
    /onLog: label => \{[\s\S]*?if \(label === "exit"\)[\s\S]*?bridgeReadyPromise = null;/,
  );
});

test("non-2xx NDJSON emits one rejection with the parsed payload", async () => {
  const events = [];
  const server = http.createServer((_request, response) => {
    response.writeHead(500, { "Content-Type": "application/x-ndjson" });
    response.end(`${JSON.stringify({
      type: "error",
      error: "登录状态已失效",
      code: "auth_session_rejected",
      payload: { reason: "expired" },
    })}\n`);
  });
  const tempRoot = fs.mkdtempSync(path.join(os.tmpdir(), "shuying-bridge-envelope-"));
  await new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", resolve);
  });

  const address = server.address();
  const controller = createBridgeController({
    rootDir: root,
    dataDir: path.join(tempRoot, "data"),
    installRootDir: tempRoot,
    port: address.port,
  });

  try {
    await assert.rejects(
      controller.requestStream("/stream", { onEvent: event => events.push(event) }),
      error => {
        assert.equal(error.statusCode, 500);
        assert.deepEqual(error.payload, {
          type: "error",
          error: "登录状态已失效",
          code: "auth_session_rejected",
          payload: { reason: "expired" },
        });
        return true;
      },
    );
    assert.deepEqual(events, [], "non-2xx error bodies must not be delivered as stream events");
  } finally {
    await new Promise(resolve => server.close(resolve));
    fs.rmSync(tempRoot, { recursive: true, force: true });
  }
});

test("2xx NDJSON keeps incremental stream events and resolves the terminal event", async () => {
  const events = [];
  const server = http.createServer((_request, response) => {
    response.writeHead(200, { "Content-Type": "application/x-ndjson" });
    response.write(`${JSON.stringify({ type: "started", taskId: "task-1" })}\n`);
    response.end(`${JSON.stringify({ type: "completed", taskId: "task-1" })}\n`);
  });
  const tempRoot = fs.mkdtempSync(path.join(os.tmpdir(), "shuying-bridge-stream-"));
  await new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", resolve);
  });

  const address = server.address();
  const controller = createBridgeController({
    rootDir: root,
    dataDir: path.join(tempRoot, "data"),
    installRootDir: tempRoot,
    port: address.port,
  });

  try {
    const terminal = await controller.requestStream("/stream", { onEvent: event => events.push(event) });
    assert.deepEqual(events, [
      { type: "started", taskId: "task-1" },
      { type: "completed", taskId: "task-1" },
    ]);
    assert.deepEqual(terminal, { type: "completed", taskId: "task-1" });
  } finally {
    await new Promise(resolve => server.close(resolve));
    fs.rmSync(tempRoot, { recursive: true, force: true });
  }
});
