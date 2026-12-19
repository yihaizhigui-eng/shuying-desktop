const path = require("node:path");
const fs = require("node:fs");
const os = require("node:os");
const crypto = require("node:crypto");
const http = require("node:http");
const { Readable, Transform } = require("node:stream");
const { pipeline } = require("node:stream/promises");
const { fileURLToPath } = require("node:url");
const { execFile, spawn, spawnSync } = require("node:child_process");
const net = require("node:net");
const { createBridgeController, redactLogText, redactLogValue } = require("./bridge-process");
const { createExportLocationStore } = require("./export-location");
const { readTextFile } = require("./read-text-file");
const {
  configureElectronAppPaths,
  createPortableLayout,
  ensurePortableDirectories,
  resolveInternalClientSmokeDataDir,
  restoreElectronShellEnvironment,
} = require("./portable-paths");

// Older launchers and the local development script used to replace the shell
// profile variables before Electron started. Restore the captured Windows user
// profile before Electron resolves shell folders or creates a native dialog.
restoreElectronShellEnvironment(process.env);
const { app, BrowserWindow, Menu, dialog, ipcMain, shell, clipboard, utilityProcess, WebContentsView } = require("electron");

// Ask Chromium's renderer/GPU processes for the discrete adapter on hybrid
// systems. Python inference still locks its own CUDA UUID and DirectML DXGI
// index; this switch is only the Electron composition/video preference.
app.commandLine.appendSwitch("force_high_performance_gpu");

// The embedded MagineCanvas dev server listens on a fixed port.  Electron's
// default behavior allows a second main process to start, which then races the
// first process for that port and leaves the iframe with stale Next chunks.
// Acquire the app lock before any window, bridge, or canvas server can start.
// The client smoke has its own data directory and reserved bridge port. Let
// that explicit test process run beside a user's open client without changing
// the single-instance behavior of every ordinary or packaged launch.
const isolatedClientSmoke = process.env.SHUYING_ELECTRON_CLIENT_SMOKE === "1";
const hasSingleInstanceLock = isolatedClientSmoke || app.requestSingleInstanceLock();
if (!hasSingleInstanceLock) {
  app.quit();
  process.exit(0);
}

function systemDesktopPathBeforePortableEnvironment() {
  const candidates = [process.env.SHUYING_SYSTEM_DESKTOP_DIR];
  for (const root of [
    process.env.OneDrive,
    process.env.ONEDRIVE,
    process.env.OneDriveConsumer,
    process.env.OneDriveCommercial,
    process.env.SHUYING_LEGACY_USERPROFILE,
    process.env.SHUYING_LEGACY_HOME,
  ]) {
    if (!root) continue;
    candidates.push(path.join(root, "Desktop"), path.join(root, "桌面"));
  }
  try {
    candidates.push(app.getPath("desktop"));
  } catch (_error) {
    // Some isolated Electron sessions cannot resolve the shell folder API.
  }
  for (const root of [
    process.env.USERPROFILE,
    process.env.HOME,
  ]) {
    if (!root) continue;
    candidates.push(path.join(root, "Desktop"), path.join(root, "桌面"));
  }
  for (const candidate of candidates) {
    if (!candidate) continue;
    try {
      if (fs.statSync(candidate).isDirectory()) return path.resolve(candidate);
    } catch (_error) {
      // Try the next real user-profile candidate.
    }
  }
  return "";
}

const SYSTEM_DESKTOP_PATH = systemDesktopPathBeforePortableEnvironment();
if (SYSTEM_DESKTOP_PATH) process.env.SHUYING_SYSTEM_DESKTOP_DIR = SYSTEM_DESKTOP_PATH;

const APP_DIR = app.isPackaged ? app.getAppPath() : path.resolve(__dirname, "..");
const ROOT_DIR = app.isPackaged ? process.resourcesPath : APP_DIR;
const UPDATE_ROOT_DIR = ROOT_DIR;
const PACKAGE_ROOT_DIR = ROOT_DIR;
const INTERNAL_CLIENT_SMOKE_DATA_DIR = "";
const PORTABLE_LAYOUT = createPortableLayout(PACKAGE_ROOT_DIR, {
  dataDir: path.join(PACKAGE_ROOT_DIR, "data"),
});
ensurePortableDirectories(PORTABLE_LAYOUT);
// Keep the Electron process attached to the real Windows user profile. Native
// file dialogs resolve Desktop and other shell locations from USERPROFILE /
// APPDATA; redirecting those variables makes the sidebar point at a synthetic
// portable profile. The backend child receives its isolated environment in
// bridge-process.js, while Electron storage is kept portable via app.setPath.
configureElectronAppPaths(app, PORTABLE_LAYOUT);
const exportLocationStore = createExportLocationStore({
  dataDir: PORTABLE_LAYOUT.data,
  fallbackDirectory: PORTABLE_LAYOUT.exports,
  getDesktopPath: () => SYSTEM_DESKTOP_PATH,
  blockedDirectoryRoots: [path.join(PORTABLE_LAYOUT.data, "profile")],
});
const UI_ENTRY = path.join(APP_DIR, "ui", "index.html");
const STARTUP_WARNINGS = [];
const STARTUP_TIMING_ENABLED = process.env.SHUYING_STARTUP_TIMING === "1";
const STARTUP_STARTED_AT = Date.now();
const startupMilestones = { processStarted: 0 };

function recordStartupMilestone(name, detail = {}) {
  if (!STARTUP_TIMING_ENABLED || startupMilestones[name] !== undefined) return;
  startupMilestones[name] = Date.now() - STARTUP_STARTED_AT;
  process.stdout.write(`SHUYING_STARTUP_TIMING ${JSON.stringify({ ...startupMilestones, ...detail })}\n`);
}

async function finishStartupTimingProbe() {
  if (!STARTUP_TIMING_ENABLED) return;
  if (
    process.env.SHUYING_STARTUP_TIMING_CANVAS_OPTIONAL === "1"
    && startupMilestones.canvasProcessStarted === undefined
  ) {
    recordStartupMilestone("canvasUnavailable", { reason: "canvas runtime dependency missing" });
    recordStartupMilestone("startupComplete");
    app.quit();
    return;
  }
  const deadline = Date.now() + 30_000;
  while (Date.now() < deadline && !(await isMagineCanvasReady())) {
    await new Promise(resolve => setTimeout(resolve, 100));
  }
  if (!(await isMagineCanvasReady())) {
    process.stderr.write("SHUYING_STARTUP_TIMING_ERROR canvas did not become ready\n");
    app.exit(1);
    return;
  }
  recordStartupMilestone("canvasReady");
  recordStartupMilestone("startupComplete");
  app.quit();
}

if (process.platform === "win32") {
  app.setAppUserModelId("org.community.creatordesktop");
}

function crashLogPath() {
  try {
    const dir = PORTABLE_LAYOUT.logs;
    fs.mkdirSync(dir, { recursive: true });
    return path.join(dir, "startup-errors.log");
  } catch (_error) {
    const dir = path.join(PACKAGE_ROOT_DIR, "logs");
    fs.mkdirSync(dir, { recursive: true });
    return path.join(dir, "startup-errors.log");
  }
}

function writeStartupDiagnostic(title, error, extra = {}) {
  const detail = [
    `[${new Date().toISOString()}] ${title}`,
    `message: ${String(error && error.message ? error.message : error || "")}`,
    extra.filePath ? `file: ${extra.filePath}` : "",
    error && error.stack ? `stack:\n${error.stack}` : "",
    "",
  ].filter(Boolean).join("\n");
  try {
    fs.appendFileSync(crashLogPath(), detail, "utf8");
  } catch (_error) {
    // Do not allow diagnostics to become a second startup failure.
  }
}

function relativeAppPath(filePath) {
  try {
    return path.relative(ROOT_DIR, path.resolve(filePath)) || path.basename(filePath);
  } catch (_error) {
    return String(filePath || "");
  }
}

function configReadWarning(filePath, error) {
  const name = relativeAppPath(filePath);
  return {
    title: "配置文件格式不正确",
    reason: `述影读取 ${name} 时发现格式不对，通常是更新包写入不完整、文件被手动改坏，或者复制时混入了多余字符。`,
    actions: [
      "先关闭述影，再双击 Check-ShuYing-PC.cmd 做本地校验。",
      "如果刚更新过软件，请重新安装或重新应用最新更新包。",
      `如果你手动改过 ${name}，请把它恢复成标准 JSON 格式后再启动。`,
    ],
    detail: `文件：${name}\n错误摘要：${String(error && error.message ? error.message : error || "无法读取")}`,
  };
}

function formatUserFacingError(error, origin = "") {
  const message = String(error && error.message ? error.message : error || "未知错误");
  const isJsonError = error instanceof SyntaxError && /JSON|Unexpected token|not valid/i.test(message);
  const reason = isJsonError
    ? "述影启动时读取到一个格式不正确的配置文件，程序无法按原样继续。"
    : "述影主程序遇到了没有被正常处理的异常。";
  const actions = isJsonError
    ? [
      "先关闭述影。",
      "双击软件目录里的 Check-ShuYing-PC.cmd 做本地校验。",
      "如果校验提示配置损坏，请重新安装最新版本，或重新应用完整更新包。",
    ]
    : [
      "先重启述影再试一次。",
      "如果仍然出现，请双击 Check-ShuYing-PC.cmd 做本地校验。",
      "把诊断日志发给技术支持，方便定位是哪一步失败。",
    ];
  return {
    title: "述影启动遇到问题",
    message: [
      "为什么会这样：",
      reason,
      "",
      "怎么解决：",
      ...actions.map((item, index) => `${index + 1}. ${item}`),
      "",
      `诊断日志：${crashLogPath()}`,
      `错误摘要：${message}`,
      origin ? `来源：${origin}` : "",
    ].filter(Boolean).join("\n"),
  };
}

function showUserFacingFatalError(error, origin = "") {
  writeStartupDiagnostic("main process fatal error", error, { origin });
  const friendly = formatUserFacingError(error, origin);
  if (process.env.SHUYING_ELECTRON_CLIENT_SMOKE === "1") {
    console.error(`${friendly.title}\n${friendly.message}`);
    return;
  }
  try {
    dialog.showErrorBox(friendly.title, friendly.message);
  } catch (_error) {
    console.error(`${friendly.title}\n${friendly.message}`);
  }
}

process.on("uncaughtException", error => {
  showUserFacingFatalError(error, "主进程启动");
  app.exit(1);
});

process.on("unhandledRejection", reason => {
  const error = reason instanceof Error ? reason : new Error(String(reason || "后台任务异常"));
  showUserFacingFatalError(error, "后台任务");
});

function readJsonFile(filePath) {
  try {
    const text = fs.readFileSync(filePath, "utf8").replace(/^\uFEFF/, "");
    const parsed = JSON.parse(text);
    return parsed && typeof parsed === "object" ? parsed : {};
  } catch (error) {
    const warning = configReadWarning(filePath, error);
    STARTUP_WARNINGS.push(warning);
    writeStartupDiagnostic(warning.title, error, { filePath });
    return {};
  }
}

const PACKAGE_META = readJsonFile(path.join(APP_DIR, "package.json"));
const APP_VERSION = String(PACKAGE_META.version || "0.0.0");
const CONFIGURED_BRIDGE_PORT = Number(process.env.SHUYING_PC_BRIDGE_PORT || "0");
const BRIDGE_HOST = "127.0.0.1";
const UPDATE_SETTINGS_VERSION = 4;
const UPDATE_DOWNLOAD_PROGRESS_CHANNEL = "shuying:update-download-progress";
const STARTUP_BACKGROUND_COLOR = "#07080d";
const DOUYIN_ANONYMOUS_COOKIE_NAMES = new Set([
  "ttwid", "UIFID", "UIFID_TEMP", "s_v_web_id", "__ac_nonce", "__ac_signature",
  "odin_tt", "device_web_cpu_core", "device_web_memory_size", "architecture",
  "x-web-secsdk-uid", "biz_trace_id", "enter_pc_once", "is_dash_user",
  "strategyABtestKey", "dy_swidth", "dy_sheight", "stream_recommend_feed_params",
  "hevc_supported", "IsDouyinActive", "__security_mc_1_s_sdk_crypt_sdk",
  "bd_ticket_guard_client_data", "bd_ticket_guard_client_web_domain", "msToken",
]);
function firstExistingPath(candidates) {
  return candidates.find(candidate => fs.existsSync(candidate)) || candidates[0];
}

function resolveBundledRuntimeBinary(name, rootDir = ROOT_DIR) {
  const fileName = path.basename(String(name || ""));
  if (!fileName) return "";
  const stem = path.basename(fileName, path.extname(fileName));
  const exeName = path.extname(fileName) ? fileName : `${stem}.exe`;
  return firstExistingPath([
    path.join(rootDir, "b", "r", "resources", "extra_resources", "ffmpeg", exeName),
    path.join(rootDir, "resources", "b", "r", "resources", "extra_resources", "ffmpeg", exeName),
    path.join(rootDir, "backend", "python", "runtime_local", "resources", "extra_resources", "ffmpeg", exeName),
    path.join(rootDir, "resources", "backend", "python", "runtime_local", "resources", "extra_resources", "ffmpeg", exeName),
  ]);
}

function resolveAppIconPath(rootDir) {
  const iconFile = process.platform === "win32" ? "app_icon.ico" : "app_icon.png";
  return firstExistingPath([
    path.join(rootDir, "b", "assets", iconFile),
    path.join(rootDir, "resources", "b", "assets", iconFile),
    path.join(rootDir, "backend", "python", "assets", iconFile),
    path.join(rootDir, "resources", "backend", "python", "assets", iconFile),
  ]);
}

const APP_ICON_PATH = resolveAppIconPath(ROOT_DIR);
const BRIDGE_ROUTE_TIMEOUTS = [
  // These GETs initialize their Python modules on first use. The installed
  // cold skill scan takes over five seconds; a short polling timeout would
  // disconnect a valid initialization before its response is available.
  { pattern: /^\/skill-review\/scan(?:\?|$)/, method: "GET", timeoutMs: 30 * 1000 },
  { pattern: /^\/auto-edit\/status(?:\?|$)/, method: "GET", timeoutMs: 30 * 1000 },
  { pattern: /^\/diagnostics(?:\?|$)/, method: "GET", timeoutMs: 30 * 1000 },
  { pattern: /^\/voice\/status(?:\?|$)/, method: "GET", timeoutMs: 30 * 1000 },
  { pattern: /^\/tasks(?:\?|$)/, method: "GET", timeoutMs: 30 * 1000 },
  // A first full-sensing task may trigger lazy Python imports before the
  // runner starts.  Keep this request alive; subsequent task polling still
  // uses the normal short transport timeout.
  { pattern: /^\/video-extract\/preflight(?:\?|$)/, method: "POST", timeoutMs: 18 * 1000 },
  { pattern: /^\/tasks(?:\?|$)/, method: "POST", timeoutMs: 60 * 1000 },
  // A recognition worker can hold the task-store lock while persisting a
  // large evidence snapshot.  Poll the individual task long enough to read
  // that snapshot instead of dropping the live progress view at 5 seconds.
  { pattern: /^\/tasks\/[^/?]+(?:\?|$)/, method: "GET", timeoutMs: 30 * 1000 },
  { pattern: /^\/settings\/test(?:\?|$)/, timeoutMs: 75 * 1000 },
  { pattern: /^\/settings\/api-billing(?:\?|$)/, timeoutMs: 75 * 1000 },
  { pattern: /^\/settings\/official-web\/login(?:\?|$)/, timeoutMs: 60 * 1000 },
  { pattern: /^\/settings\/official-web\/test(?:\?|$)/, timeoutMs: 45 * 1000 },
  // Login synchronously contacts the auth server and then verifies membership
  // plus this machine's device authorization before the renderer may proceed.
  { pattern: /^\/auth\/login(?:\?|$)/, method: "POST", timeoutMs: 70 * 1000 },
  // Device unbind can try compatible endpoint variants and must then
  // synchronously confirm subscription/device state before the UI reports it.
  { pattern: /^\/auth\/device\/unbind(?:\?|$)/, method: "POST", timeoutMs: 70 * 1000 },
  // Dialog modification is a model generation request; the backend owns its
  // adaptive budget, so Electron must not impose a second absolute deadline.
  { pattern: /^\/rewrite\/dialog-modify(?:\?|$)/, timeoutMs: 0 },
];

let mainWindow = null;
let secondInstanceFocusPending = false;
const magineBrowserOverlayViews = new Map();
let lastUpdateDownloadProgressEmitAt = 0;
let activeUpdateCheckPromise = null;
const activeUpdatePackageDownloads = new Map();
let bridgeLog = null;
let bridgeController = null;
let bridgeReadyPromise = null;
let runtimeIntegrityRepairState = { required: false, error: "" };
let activeBridgePort = CONFIGURED_BRIDGE_PORT || 0;
let bridgeShutdownComplete = false;
let bridgeShutdownPromise = null;
let activeDouyinVerificationCancel = null;
const isClientSmoke = process.env.SHUYING_ELECTRON_CLIENT_SMOKE === "1";
const MAGINE_CANVAS_PORT = 3100;
const MAGINE_CANVAS_DIR = path.join(APP_DIR, "vendor", "magine-canvas");
const MAGINE_CANVAS_STANDALONE_DIR_NAME = "magine-canvas-next-standalone";
const MAGINE_CANVAS_READY_CHANNEL = "shuying:magine-canvas-ready";
let magineCanvasProcess = null;
let magineCanvasReadyState = "pending";
let magineCanvasReadyError = "";
let magineCanvasReadyMonitor = null;
const magineCanvasReadyWaiters = new Set();
// The renderer smoke uses this queue to exercise native-file-picker UI paths
// without showing a modal dialog in CI. It is populated only by runClientSmoke.
let clientSmokeFileSelectionQueue = [];

app.on("second-instance", () => {
  if (!mainWindow || mainWindow.isDestroyed()) {
    secondInstanceFocusPending = true;
    return;
  }
  if (mainWindow.isMinimized()) mainWindow.restore();
  if (!mainWindow.isVisible()) mainWindow.show();
  mainWindow.focus();
});

function runtimeRootCandidatePaths() {
  const exeDir = process.execPath ? path.dirname(process.execPath) : "";
  const resourcesDir = process.resourcesPath ? path.resolve(process.resourcesPath) : "";
  const appPath = typeof app.getAppPath === "function" ? path.resolve(app.getAppPath()) : "";
  const roots = [
    exeDir,
    resourcesDir && path.basename(resourcesDir).toLowerCase() === "resources" ? path.dirname(resourcesDir) : "",
    resourcesDir,
    appPath && path.basename(appPath).toLowerCase() === "app.asar" ? path.dirname(path.dirname(appPath)) : "",
    ROOT_DIR && path.basename(ROOT_DIR).toLowerCase() === "resources" ? path.dirname(ROOT_DIR) : "",
    ROOT_DIR && path.basename(ROOT_DIR).toLowerCase() === "app.asar" ? path.dirname(path.dirname(ROOT_DIR)) : "",
    ROOT_DIR,
    UPDATE_ROOT_DIR,
    path.join(PACKAGE_ROOT_DIR, "a"),
    path.join(PACKAGE_ROOT_DIR, "SY"),
    PACKAGE_ROOT_DIR,
  ];
  const expanded = roots.flatMap(candidate => candidate ? [
    candidate,
    path.join(candidate, "a"),
    path.join(candidate, "SY"),
  ] : []);
  return [...new Set(expanded
    .filter(Boolean)
    .map(item => path.resolve(item)))];
}

function bundledAppRuntimeRoot() {
  return runtimeRootCandidatePaths().find(candidate => (
    fileExists(path.join(candidate, "resources", "app.asar"))
  )) || "";
}

function completePatchableRuntimeRoot() {
  return runtimeRootCandidatePaths().find(candidate => (
    fileExists(path.join(candidate, "resources", "app.asar"))
    && runtimeExecutablePath(candidate)
  )) || "";
}

function hasPatchablePackagedRuntime() {
  return Boolean(completePatchableRuntimeRoot() || bundledAppRuntimeRoot());
}
// 源码版由维护者通过 Git 更新，没有安装包更新源。
const UPDATE_FEATURE_ENABLED = false;
const UPDATE_INSTALL_ENABLED = false;
const UPDATE_INSTALL_DISABLED_MESSAGE = "请使用 Git 拉取最新的开源代码。";
const RENDERER_STARTUP_READY_SCRIPT = `
  new Promise(resolve => {
    const afterPaint = callback => {
      if (typeof requestAnimationFrame === "function") {
        requestAnimationFrame(() => requestAnimationFrame(callback));
      } else {
        setTimeout(callback, 80);
      }
    };
    const done = () => afterPaint(() => {
      const appRoot = document.getElementById("app");
      resolve(Boolean(appRoot && appRoot.children.length));
    });
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", done, { once: true });
    } else {
      done();
    }
  })
`;

function magineCanvasReadyPayload() {
  return {
    ready: magineCanvasReadyState === "ready",
    state: magineCanvasReadyState,
    error: magineCanvasReadyError,
  };
}

function publishMagineCanvasReady(nextState, error = "") {
  const normalizedState = nextState === "ready" || nextState === "failed" ? nextState : "pending";
  if (normalizedState === "pending") return;
  const normalizedError = normalizedState === "failed"
    ? String(error && error.message ? error.message : error || "无限画布服务未就绪")
    : "";
  if (magineCanvasReadyState === normalizedState && magineCanvasReadyError === normalizedError) return;
  magineCanvasReadyState = normalizedState;
  magineCanvasReadyError = normalizedError;
  const payload = magineCanvasReadyPayload();
  for (const resolve of magineCanvasReadyWaiters) resolve(payload);
  magineCanvasReadyWaiters.clear();
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send(MAGINE_CANVAS_READY_CHANNEL, payload);
  }
}

function waitForMagineCanvasReady() {
  if (magineCanvasReadyState !== "pending") return Promise.resolve(magineCanvasReadyPayload());
  return new Promise(resolve => magineCanvasReadyWaiters.add(resolve));
}

function isMagineCanvasReady(timeoutMs = 700) {
  return new Promise(resolve => {
    const request = http.get(`http://127.0.0.1:${MAGINE_CANVAS_PORT}/`, response => {
      response.resume();
      resolve(response.statusCode >= 200 && response.statusCode < 500);
    });
    request.on("error", () => resolve(false));
    request.setTimeout(timeoutMs, () => {
      request.destroy();
      resolve(false);
    });
  });
}

function monitorMagineCanvasReadiness() {
  if (magineCanvasReadyMonitor || magineCanvasReadyState !== "pending") return;
  magineCanvasReadyMonitor = (async () => {
    while (magineCanvasReadyState === "pending") {
      if (await isMagineCanvasReady()) {
        publishMagineCanvasReady("ready");
        return;
      }
      if (!magineCanvasProcess) {
        publishMagineCanvasReady("failed", "无限画布进程在就绪前退出。");
        return;
      }
      await new Promise(resolve => setTimeout(resolve, 200));
    }
  })()
    .catch(error => publishMagineCanvasReady("failed", error))
    .finally(() => {
      magineCanvasReadyMonitor = null;
    });
}

function envPathValue(env = process.env) {
  return env.PATH || env.Path || env.path || "";
}

function resolveExecutableOnPath(fileName) {
  const name = path.basename(String(fileName || ""));
  if (!name) return "";
  for (const segment of envPathValue().split(path.delimiter)) {
    const dir = String(segment || "").trim();
    if (!dir) continue;
    const candidate = path.join(dir, name);
    try {
      if (fs.statSync(candidate).isFile()) return candidate;
    } catch (_error) {
      // Try the next PATH segment.
    }
  }
  return "";
}

function resolveDevNodeExecutable() {
  const candidates = [
    process.env.SHUYING_NODE_PATH,
    process.env.npm_node_execpath,
    process.env.npm_execpath ? path.join(path.dirname(process.env.npm_execpath), "node.exe") : "",
    resolveExecutableOnPath(process.platform === "win32" ? "node.exe" : "node"),
  ].filter(Boolean);
  for (const candidate of candidates) {
    try {
      if (fs.statSync(candidate).isFile()) return candidate;
    } catch (_error) {
      // Try the next configured Node executable.
    }
  }
  return "";
}

function magineCanvasDevServerCommand() {
  const nodeExe = resolveDevNodeExecutable();
  const nextCli = path.join(MAGINE_CANVAS_DIR, "node_modules", "next", "dist", "bin", "next");
  if (!nodeExe) {
    throw new Error("Cannot start MagineCanvas dev server because node.exe was not found on PATH.");
  }
  if (!fs.existsSync(nextCli)) {
    throw new Error(`Cannot start MagineCanvas dev server because Next CLI is missing: ${nextCli}`);
  }
  return {
    command: nodeExe,
    args: [nextCli, "dev", "-p", String(MAGINE_CANVAS_PORT)],
  };
}

async function startMagineCanvasServer() {
  // 可选画布由开发者主动安装或显式启用，默认不连接其他本机进程。
  if (process.env.SHUYING_ENABLE_CANVAS !== "1") {
    publishMagineCanvasReady("failed", "请另行启动述影漫界，并按 README 启用本机画布。");
    return;
  }
  if (magineCanvasProcess) {
    monitorMagineCanvasReadiness();
    return;
  }
  if (await isMagineCanvasReady()) {
    publishMagineCanvasReady("ready");
    return;
  }
  if (app.isPackaged) {
    startPackagedMagineCanvasServer();
    return;
  }
  if (!fs.existsSync(path.join(MAGINE_CANVAS_DIR, "package.json"))) {
    reportMagineCanvasStartupProblem(
      "MagineCanvas source directory is missing",
      new Error(`Missing ${path.join(MAGINE_CANVAS_DIR, "package.json")}`),
    );
    return;
  }
  try {
    const launch = magineCanvasDevServerCommand();
    magineCanvasProcess = spawn(launch.command, launch.args, {
      cwd: MAGINE_CANVAS_DIR,
      env: {
        ...process.env,
        NEXT_PUBLIC_MAGINE_LEARNING_EDITION: "1",
        MAGINE_SHUYING_EMBED: "1",
        ELECTRON_NEXT_PORT: String(MAGINE_CANVAS_PORT),
        PORT: String(MAGINE_CANVAS_PORT),
      },
      windowsHide: true,
      stdio: ["ignore", "pipe", "pipe"],
    });
    recordStartupMilestone("canvasProcessStarted", { canvasMode: "development" });
    magineCanvasProcess.stdout?.on("data", data => appendMagineCanvasLog(data));
    magineCanvasProcess.stderr?.on("data", data => appendMagineCanvasLog(data));
    magineCanvasProcess.once("error", error => {
      writeStartupDiagnostic("MagineCanvas startup failed", error);
      publishMagineCanvasReady("failed", error);
    });
    magineCanvasProcess.once("exit", (code, signal) => {
      if (code && code !== 0) {
        writeStartupDiagnostic("MagineCanvas exited", new Error(`exit ${code}${signal ? ` ${signal}` : ""}`));
      }
      if (magineCanvasReadyState === "pending") {
        publishMagineCanvasReady("failed", `无限画布进程在就绪前退出（code=${code === null ? "null" : code}）。`);
      }
      magineCanvasProcess = null;
    });
    monitorMagineCanvasReadiness();
  } catch (error) {
    writeStartupDiagnostic("MagineCanvas startup setup failed", error);
    publishMagineCanvasReady("failed", error);
  }
}

function magineCanvasStandaloneRoot() {
  return path.join(ROOT_DIR, "b", "r", MAGINE_CANVAS_STANDALONE_DIR_NAME);
}

function magineCanvasLogPath() {
  fs.mkdirSync(PORTABLE_LAYOUT.logs, { recursive: true });
  return path.join(PORTABLE_LAYOUT.logs, "magine-canvas-next.log");
}

function appendMagineCanvasLog(chunk) {
  try {
    fs.appendFileSync(magineCanvasLogPath(), String(chunk || ""), "utf8");
  } catch (_error) {
    // Startup diagnostics already cover process-level failures.
  }
}

function reportMagineCanvasStartupProblem(title, error) {
  writeStartupDiagnostic(title, error);
  publishMagineCanvasReady("failed", error || title);
  STARTUP_WARNINGS.push({
    title: "无限画布启动失败",
    reason: "内置无限画布运行文件缺失或启动失败，画布服务没有监听 127.0.0.1:3100。",
    actions: [
      "先关闭述影，再双击 Check-ShuYing-PC.cmd 做本地校验。",
      "如果刚更新过软件，请重新安装或重新应用包含无限画布运行文件的完整更新包。",
    ],
    detail: `错误摘要：${String(error && error.message ? error.message : error || title)}\n日志：${crashLogPath()}`,
  });
}

function startPackagedMagineCanvasServer() {
  const root = magineCanvasStandaloneRoot();
  const serverJs = path.join(root, "server.js");
  if (!fs.existsSync(serverJs)) {
    reportMagineCanvasStartupProblem("MagineCanvas standalone server is missing", new Error(`Missing ${serverJs}`));
    return;
  }
  const cacheRoot = path.join(PORTABLE_LAYOUT.data, "magine-cache");
  try {
    fs.mkdirSync(cacheRoot, { recursive: true });
  } catch (error) {
    reportMagineCanvasStartupProblem("MagineCanvas cache directory is not writable", error);
    return;
  }
  try {
    magineCanvasProcess = utilityProcess.fork(serverJs, [], {
      cwd: root,
      env: {
        ...process.env,
        PORT: String(MAGINE_CANVAS_PORT),
        ELECTRON_NEXT_PORT: String(MAGINE_CANVAS_PORT),
        HOSTNAME: "127.0.0.1",
        HOST: "127.0.0.1",
        NODE_ENV: "production",
        NODE_PATH: path.join(root, "_standalone_vendor"),
        NEXT_PUBLIC_MAGINE_LEARNING_EDITION: "1",
        MAGINE_SHUYING_EMBED: "1",
        MAGINE_CACHE_ROOT: cacheRoot,
        MAGINE_INSTALL_CACHE_ROOT: path.join(PACKAGE_ROOT_DIR, "magine-cache"),
        MAGINE_DESKTOP_DIR: SYSTEM_DESKTOP_PATH || "",
        NEXT_TELEMETRY_DISABLED: "1",
      },
      stdio: "pipe",
      serviceName: "ShuYing MagineCanvas Local Server",
    });
    recordStartupMilestone("canvasProcessStarted", { canvasMode: "standalone" });
    magineCanvasProcess.stdout?.on("data", data => appendMagineCanvasLog(data));
    magineCanvasProcess.stderr?.on("data", data => appendMagineCanvasLog(data));
    magineCanvasProcess.once("error", error => {
      reportMagineCanvasStartupProblem("MagineCanvas standalone startup failed", error);
    });
    magineCanvasProcess.once("exit", (code, signal) => {
      if (code && code !== 0) {
        reportMagineCanvasStartupProblem("MagineCanvas standalone exited", new Error(`exit ${code}${signal ? ` ${signal}` : ""}`));
      }
      if (magineCanvasReadyState === "pending") {
        publishMagineCanvasReady("failed", `无限画布进程在就绪前退出（code=${code === null ? "null" : code}）。`);
      }
      magineCanvasProcess = null;
    });
    monitorMagineCanvasReadiness();
  } catch (error) {
    magineCanvasProcess = null;
    reportMagineCanvasStartupProblem("MagineCanvas standalone startup setup failed", error);
  }
}

function stopMagineCanvasServer() {
  if (!magineCanvasProcess || magineCanvasProcess.killed) return;
  try {
    magineCanvasProcess.kill();
  } catch (error) {
    writeStartupDiagnostic("MagineCanvas shutdown failed", error);
  }
  magineCanvasProcess = null;
}

function readPackagedUpdateConfig() {
  return {endpoint: "", channel: "source"};
}

const PACKAGED_UPDATE_CONFIG = readPackagedUpdateConfig();
const ALLOW_LOCAL_UPDATE_ENDPOINT = process.env.SHUYING_ALLOW_LOCAL_UPDATE_ENDPOINT === "1";

function isLocalUpdateEndpoint(value = "") {
  const source = String(value || "").trim();
  return Boolean(source && (/^file:/i.test(source) || path.isAbsolute(source)));
}

function sanitizeUpdateEndpoint(value = "") {
  const fallback = String(PACKAGED_UPDATE_CONFIG.endpoint || "").trim();
  const source = String(value || "").trim();
  if (!source) return fallback;
  if (source === fallback) return source;
  if (isLocalUpdateEndpoint(source) && !ALLOW_LOCAL_UPDATE_ENDPOINT && !isLocalUpdateEndpoint(fallback)) {
    return fallback;
  }
  return source;
}

function manifestFlagEnabled(value) {
  if (typeof value === "string") {
    return /^(1|true|yes|required|mandatory)$/i.test(value.trim());
  }
  return Boolean(value);
}

function manifestAnyFlagEnabled(raw, keys) {
  return keys.some(key => manifestFlagEnabled(raw[key]));
}

function updatePackageRepairFlagEnabled(pkg = {}) {
  return manifestAnyFlagEnabled(pkg, [
    "repair",
    "repairUpdate",
    "repair_update",
    "sameVersionRepair",
    "same_version_repair",
    "allowSameVersion",
    "allow_same_version",
  ]);
}

function updateManifestUrgentPromptEnabled(raw = {}, selectedPackage = {}) {
  const policy = raw.updatePolicy && typeof raw.updatePolicy === "object" ? raw.updatePolicy : {};
  const keys = [
    "urgent",
    "urgentUpdate",
    "urgent_update",
    "forcePrompt",
    "force_prompt",
    "promptRequired",
    "prompt_required",
    "requiredPrompt",
    "required_prompt",
    "mandatory",
    "mandatoryUpdate",
    "mandatory_update",
    "forceUpdate",
    "force_update",
    "forceRequired",
    "force_required",
  ];
  return manifestAnyFlagEnabled(raw, keys)
    || manifestAnyFlagEnabled(policy, keys)
    || manifestAnyFlagEnabled(selectedPackage, keys);
}

function sanitizeExternalUrl(value = "") {
  const parsed = new URL(String(value || "").trim());
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    throw new Error("Only http(s) external URLs can be opened.");
  }
  return parsed.toString();
}

function sameResolvedPath(left, right) {
  const a = path.resolve(String(left || ""));
  const b = path.resolve(String(right || ""));
  return process.platform === "win32" ? a.toLowerCase() === b.toLowerCase() : a === b;
}

function isTrustedRendererUrl(value = "") {
  try {
    const parsed = new URL(String(value || ""));
    return parsed.protocol === "file:" && sameResolvedPath(fileURLToPath(parsed), UI_ENTRY);
  } catch (_error) {
    return false;
  }
}

async function openExternalUrl(value = "") {
  const url = sanitizeExternalUrl(value);
  if (isClientSmoke) return true;
  await shell.openExternal(url);
  return true;
}

function isSafeBrowserUrl(value = "") {
  try {
    const parsed = new URL(String(value || ""));
    return parsed.protocol === "http:" || parsed.protocol === "https:";
  } catch (_error) {
    return false;
  }
}

function isDouyinGuestUrl(value = "") {
  try {
    const parsed = new URL(String(value || ""));
    const host = String(parsed.hostname || "").toLowerCase();
    return (parsed.protocol === "http:" || parsed.protocol === "https:")
      && (host === "douyin.com" || host.endsWith(".douyin.com")
        || host === "iesdouyin.com" || host.endsWith(".iesdouyin.com"));
  } catch (_error) {
    return false;
  }
}

function cookieHeaderFromElectronCookies(cookies) {
  const values = new Map();
  for (const cookie of Array.isArray(cookies) ? cookies : []) {
    const name = String(cookie?.name || "").trim();
    const value = String(cookie?.value || "").trim();
    if (!name || !value || !DOUYIN_ANONYMOUS_COOKIE_NAMES.has(name)) continue;
    if (/[\x00-\x1F\x7F;]/.test(`${name}${value}`)) continue;
    values.set(name.toLowerCase(), `${name}=${value}`);
  }
  return [...values.values()].join("; ");
}

function emitDouyinBrowserStatus(status, detail = "", meta = {}) {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  mainWindow.webContents.send("shuying:douyin-browser-status", {
    status: String(status || ""),
    detail: String(detail || ""),
    ...(meta && typeof meta === "object" ? meta : {}),
  });
}

async function resolveDouyinBrowser() {
  // Resolve the customer's registered HTTPS handler. This is read-only and
  // keeps verification in the browser the customer normally uses.
  // Select an installed CDP-capable browser before starting the task. The
  // user's HTTPS association is a preference, never a download prerequisite.
  // Registry.GetValue preserves Unicode and expands REG_EXPAND_SZ values.
  const script = String.raw`
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$paths = @()
$progId = [Microsoft.Win32.Registry]::GetValue('HKEY_CURRENT_USER\Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice', 'ProgId', '')
if ($progId) {
  $paths += [Microsoft.Win32.Registry]::GetValue("HKEY_CLASSES_ROOT\$progId\shell\open\command", '', '')
}
foreach ($browser in @('msedge.exe', 'chrome.exe')) {
  foreach ($hive in @('HKEY_CURRENT_USER', 'HKEY_LOCAL_MACHINE')) {
    $paths += [Microsoft.Win32.Registry]::GetValue("$hive\Software\Microsoft\Windows\CurrentVersion\App Paths\$browser", '', '')
  }
}
ConvertTo-Json -InputObject @($paths) -Compress
`;
  const registeredPaths = await new Promise((resolve, reject) => {
    execFile(powershellExecutablePath(), [
      "-NoProfile", "-NonInteractive", "-EncodedCommand", Buffer.from(script, "utf16le").toString("base64"),
    ], { encoding: "utf8", windowsHide: true, timeout: 10000 }, (error, stdout) => {
      if (error) {
        reject(new Error("无法读取浏览器安装信息，抖音验证未启动。", { cause: error }));
        return;
      }
      try {
        const paths = JSON.parse(stdout);
        if (!Array.isArray(paths)) throw new Error("Expected browser path list");
        resolve(paths);
      } catch (cause) {
        reject(new Error("浏览器安装信息读取异常，抖音验证未启动。", { cause }));
      }
    });
  });
  const roots = [...new Set([
    process.env.ProgramFiles, process.env["ProgramFiles(x86)"], process.env.ProgramW6432,
    process.env.LOCALAPPDATA,
  ].filter(root => root && path.isAbsolute(root)))];
  const candidates = [
    ...registeredPaths,
    ...roots.map(root => path.join(root, "Microsoft", "Edge", "Application", "msedge.exe")),
    ...roots.map(root => path.join(root, "Google", "Chrome", "Application", "chrome.exe")),
  ];
  const defaultCommand = String(candidates.find(value => String(value || '').trim()) || '').trim();
  const defaultExecutable = defaultCommand.match(/^"([^"]+\.exe)"/i)?.[1]
    || defaultCommand.match(/^(.+?\.exe)(?:\s|$)/i)?.[1] || '';
  const defaultName = path.basename(defaultExecutable).toLowerCase();
  const defaultIsSupported = defaultName === 'chrome.exe' || defaultName === 'msedge.exe';
  if (defaultIsSupported && path.isAbsolute(defaultExecutable)) {
    try {
      if (fs.statSync(defaultExecutable).isFile()) {
        return {
          kind: path.basename(defaultExecutable, '.exe').toLowerCase(),
          label: path.basename(defaultExecutable, '.exe'),
          executable: defaultExecutable,
          isSystemDefault: true,
        };
      }
    } catch (_error) {
      // A stale default association is a real failure; do not silently switch
      // to another browser and change the customer's workflow.
    }
  }
  for (const candidate of candidates) {
    const command = String(candidate || "").trim();
    const executable = command.match(/^"([^"]+\.exe)"/i)?.[1]
      || command.match(/^(.+?\.exe)(?:\s|$)/i)?.[1] || "";
    if (!path.isAbsolute(executable)) continue;
    const name = path.basename(executable).toLowerCase();
    const kind = name === "msedge.exe" ? "edge" : name === "chrome.exe" ? "chrome" : "";
    if (!kind) continue;
    try {
      if (fs.statSync(executable).isFile()) {
        return { kind, label: kind === "edge" ? "Edge" : "Chrome", executable };
      }
    } catch (error) {
      if (error.code !== "ENOENT" && error.code !== "ENOTDIR") throw error;
    }
  }
  throw new Error("客户电脑默认浏览器需要人工验证，当前任务不具备跨浏览器页面读取能力。");
}

async function openDouyinInSystemDefaultBrowser(url) {
  const safeUrl = sanitizeExternalUrl(url);
  if (isClientSmoke) return true;
  await shell.openExternal(safeUrl);
  return true;
}

function reserveLoopbackPort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const address = server.address();
      const port = address && typeof address === "object" ? address.port : 0;
      server.close(error => error ? reject(error) : resolve(port));
    });
  });
}

function readJsonUrl(url, timeoutMs) {
  return new Promise((resolve, reject) => {
    const request = http.get(url, response => {
      let text = "";
      response.setEncoding("utf8");
      response.once("error", reject);
      response.on("data", chunk => { text += chunk; });
      response.once("end", () => {
        if (response.statusCode < 200 || response.statusCode >= 300) {
          reject(new Error(`验证浏览器调试接口返回 HTTP ${response.statusCode || 0}。`));
          return;
        }
        try { resolve(JSON.parse(text)); } catch (_error) { reject(new Error("验证浏览器调试接口返回格式不正确。")); }
      });
    });
    request.once("error", reject);
    request.setTimeout(Math.max(500, timeoutMs), () => {
      request.destroy(new Error("验证浏览器调试接口连接超时。"));
    });
  });
}

class LocalDevToolsSocket {
  constructor(wsUrl) {
    const parsed = new URL(wsUrl);
    if (parsed.protocol !== "ws:") throw new Error("验证浏览器调试地址不是本机 ws 连接。 ");
    this.hostname = parsed.hostname;
    this.port = Number(parsed.port || 80);
    this.path = `${parsed.pathname}${parsed.search}`;
    this.socket = null;
    this.buffer = Buffer.alloc(0);
    this.handshakeDone = false;
    this.messageId = 0;
    this.pending = new Map();
    this.eventListeners = new Set();
    this.handshakeResolve = null;
    this.handshakeReject = null;
  }

  onEvent(listener) {
    if (typeof listener === "function") this.eventListeners.add(listener);
    return () => this.eventListeners.delete(listener);
  }

  connect(timeoutMs = 10000) {
    return new Promise((resolve, reject) => {
      this.handshakeResolve = resolve;
      this.handshakeReject = reject;
      const key = crypto.randomBytes(16).toString("base64");
      const socket = net.connect(this.port, this.hostname);
      this.socket = socket;
      const timer = setTimeout(() => this.fail(new Error("验证浏览器调试连接超时。")), timeoutMs);
      socket.on("connect", () => {
        socket.write([
          `GET ${this.path} HTTP/1.1`,
          `Host: ${this.hostname}:${this.port}`,
          "Upgrade: websocket",
          "Connection: Upgrade",
          `Sec-WebSocket-Key: ${key}`,
          "Sec-WebSocket-Version: 13",
          "",
          "",
        ].join("\r\n"));
      });
      socket.on("data", chunk => {
        this.buffer = Buffer.concat([this.buffer, chunk]);
        if (!this.handshakeDone) {
          const end = this.buffer.indexOf(Buffer.from("\r\n\r\n"));
          if (end < 0) return;
          const headers = this.buffer.subarray(0, end).toString("utf8");
          this.buffer = this.buffer.subarray(end + 4);
          if (!/^HTTP\/1\.1 101 /i.test(headers)) {
            clearTimeout(timer);
            this.fail(new Error("验证浏览器没有接受调试连接。"));
            return;
          }
          this.handshakeDone = true;
          clearTimeout(timer);
          const done = this.handshakeResolve;
          this.handshakeResolve = null;
          this.handshakeReject = null;
          done?.();
        }
        this.parseFrames();
      });
      socket.on("error", error => this.fail(error));
      socket.on("close", () => this.fail(new Error("验证浏览器调试连接已关闭。")));
    });
  }

  encodeFrame(opcode, payload) {
    const data = Buffer.isBuffer(payload) ? payload : Buffer.from(payload);
    const length = data.length;
    const mask = crypto.randomBytes(4);
    let header;
    if (length < 126) {
      header = Buffer.from([0x80 | opcode, 0x80 | length]);
    } else if (length <= 0xffff) {
      header = Buffer.alloc(4);
      header[0] = 0x80 | opcode;
      header[1] = 0x80 | 126;
      header.writeUInt16BE(length, 2);
    } else {
      header = Buffer.alloc(10);
      header[0] = 0x80 | opcode;
      header[1] = 0x80 | 127;
      header.writeBigUInt64BE(BigInt(length), 2);
    }
    const masked = Buffer.alloc(length);
    for (let index = 0; index < length; index += 1) masked[index] = data[index] ^ mask[index % 4];
    return Buffer.concat([header, mask, masked]);
  }

  sendFrame(opcode, payload) {
    if (!this.socket || this.socket.destroyed) throw new Error("验证浏览器调试连接已关闭。 ");
    this.socket.write(this.encodeFrame(opcode, payload));
  }

  parseFrames() {
    while (this.buffer.length >= 2) {
      const first = this.buffer[0];
      const second = this.buffer[1];
      let offset = 2;
      let length = second & 0x7f;
      if (length === 126) {
        if (this.buffer.length < 4) return;
        length = this.buffer.readUInt16BE(2);
        offset = 4;
      } else if (length === 127) {
        if (this.buffer.length < 10) return;
        const longLength = this.buffer.readBigUInt64BE(2);
        if (longLength > BigInt(Number.MAX_SAFE_INTEGER)) { this.fail(new Error("验证浏览器调试消息过大。")); return; }
        length = Number(longLength);
        offset = 10;
      }
      const masked = Boolean(second & 0x80);
      const maskOffset = masked ? 4 : 0;
      if (this.buffer.length < offset + maskOffset + length) return;
      const frameMask = masked ? this.buffer.subarray(offset, offset + 4) : null;
      let payload = this.buffer.subarray(offset + maskOffset, offset + maskOffset + length);
      this.buffer = this.buffer.subarray(offset + maskOffset + length);
      if (frameMask) {
        payload = Buffer.from(payload);
        for (let index = 0; index < payload.length; index += 1) {
          payload[index] ^= frameMask[index % 4];
        }
      }
      const opcode = first & 0x0f;
      if (opcode === 0x9) { this.sendFrame(0xA, payload); continue; }
      if (opcode === 0x8) { this.fail(new Error("验证浏览器调试连接已关闭。")); return; }
      if (opcode !== 0x1) continue;
      try {
        const message = JSON.parse(payload.toString("utf8"));
        if (message.id && this.pending.has(message.id)) {
          const entry = this.pending.get(message.id);
          this.pending.delete(message.id);
          clearTimeout(entry.timer);
          if (message.error) entry.reject(new Error(message.error.message || "验证浏览器调试命令失败。"));
          else entry.resolve(message.result || {});
        } else {
          for (const listener of this.eventListeners) listener(message);
        }
      } catch (_error) {
        this.fail(new Error("验证浏览器调试消息格式不正确。"));
        return;
      }
    }
  }

  send(method, params = {}, timeoutMs = 15000) {
    const id = ++this.messageId;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        this.pending.delete(id);
        reject(new Error(`验证浏览器调试命令超时：${method}。`));
      }, timeoutMs);
      this.pending.set(id, { resolve, reject, timer });
      try { this.sendFrame(0x1, JSON.stringify({ id, method, params })); }
      catch (error) { clearTimeout(timer); this.pending.delete(id); reject(error); }
    });
  }

  fail(error) {
    const failure = error instanceof Error ? error : new Error(String(error || "验证浏览器调试连接失败。"));
    if (!this.handshakeDone && this.handshakeReject) this.handshakeReject(failure);
    this.handshakeResolve = null;
    this.handshakeReject = null;
    for (const entry of this.pending.values()) { clearTimeout(entry.timer); entry.reject(failure); }
    this.pending.clear();
    if (this.socket && !this.socket.destroyed) this.socket.destroy();
  }

  close() {
    for (const entry of this.pending.values()) { clearTimeout(entry.timer); entry.reject(new Error("验证浏览器调试连接已关闭。")); }
    this.pending.clear();
    if (this.socket && !this.socket.destroyed) this.socket.destroy();
  }
}

async function waitForDefaultBrowserTarget(port, timeoutMs, preferredUrl = "") {
  const deadline = Date.now() + timeoutMs;
  let lastError = null;
  while (Date.now() < deadline) {
    try {
      const targets = await readJsonUrl(`http://127.0.0.1:${port}/json/list`, 1000);
      const pages = (Array.isArray(targets) ? targets : [])
        .filter(item => item.type === "page" && item.webSocketDebuggerUrl);
      const preferred = String(preferredUrl || "").trim();
      const target = preferred
        ? (() => {
          let expected = null;
          try { expected = new URL(preferred); } catch (_error) { /* The caller validates URLs. */ }
          if (!expected) return pages[0];
          // Prefer the exact document being inspected. During a redirect the
          // browser can briefly expose both the old homepage target and the
          // new video target; choosing by host alone reattaches to the old
          // execution context and makes Runtime.evaluate report `Uncaught`.
          const exact = pages.find(item => {
            try {
              const current = new URL(String(item.url || ""));
              return current.hostname === expected.hostname
                && current.pathname === expected.pathname
                && current.search === expected.search;
            } catch (_error) {
              return false;
            }
          });
          if (exact) return exact;
          const sameHost = pages.find(item => {
            try {
              const current = new URL(String(item.url || ""));
              return current.hostname === expected.hostname
                || (isDouyinGuestUrl(preferred) && isDouyinGuestUrl(current.href));
            } catch (_error) {
              return false;
            }
          });
          return sameHost || pages[0];
        })()
        : pages[0];
      if (target) return target;
    } catch (error) { lastError = error; }
    await new Promise(resolve => setTimeout(resolve, 200));
  }
  throw new Error(lastError ? `验证浏览器没有准备好调试页面：${lastError.message}` : "验证浏览器没有准备好调试页面。");
}

function browserPageState(value) {
  const state = value && typeof value === "object" ? value : {};
  const title = String(state.title || "");
  const body = String(state.body || "");
  const titleChallenge = /验证码|安全验证|captcha|challenge|human\s+verification/i.test(title);
  // Normal Douyin pages can mention generic account/site security in footer
  // copy.  That text is not proof that the current document is a challenge.
  // Require a concrete captcha/interstitial or human-action marker before
  // opening the user's visible browser window.
  const bodyChallenge = /验证码中间页|请完成[\s\S]{0,40}验证|拖动[\s\S]{0,20}(?:滑块|拼图)|点击[\s\S]{0,20}(?:验证|拼图)|captcha|verify[\s\S]{0,20}human/i.test(body);
  return {
    ...state,
    title,
    body,
    challenge: titleChallenge || bodyChallenge,
  };
}

// The client entry point does not send a per-request timeout. Keep its
// default aligned with the verified live workflow: Douyin can spend several
// seconds replacing the short-link document before the video page is ready.
async function captureDouyinAnonymousContext(url, timeoutMs = 30000, outputDir = "") {
  if (!isDouyinGuestUrl(url)) {
    throw new Error("抖音访客验证只接受抖音公开视频链接。");
  }
  const captureStartedAt = Date.now();
  void outputDir;
  let browser;
  try {
    browser = await resolveDouyinBrowser();
  } catch (error) {
    const message = String(error?.message || error);
    if (/默认浏览器需要人工验证|默认浏览器不是当前抖音自动验证支持/.test(message)) {
      await openDouyinInSystemDefaultBrowser(url);
      emitDouyinBrowserStatus(
        "challenge",
        "已打开电脑默认浏览器，请完成抖音验证后再次点击开始下载。",
        { phase: "default_browser_opened", verificationUrl: String(url) },
      );
      throw new Error("已在电脑默认浏览器打开抖音页面，请完成验证后再次点击开始下载。");
    }
    throw error;
  }
  const profileDir = fs.mkdtempSync(path.join(os.tmpdir(), "shuying-douyin-browser-"));
  let debugPort;
  try {
    debugPort = await reserveLoopbackPort();
  } catch (error) {
    try { fs.rmSync(profileDir, { recursive: true, force: true }); } catch (_cleanupError) { /* No browser owns the new profile yet. */ }
    throw error;
  }

  let browserProcess = null;
  let browserLaunchError = null;
  let cdp = null;
  let visibleBrowserOpen = false;
  let verificationShown = false;
  let verificationCancelled = false;
  const observedMediaUrls = [];
  const cancelVerification = () => { verificationCancelled = true; };
  activeDouyinVerificationCancel = cancelVerification;

  const isDouyinMediaHost = value => {
    try {
      const host = new URL(value).hostname.toLowerCase();
      return host.endsWith(".douyinvod.com") || host.endsWith(".douyinpic.com")
        || host.endsWith(".douyinstatic.com") || host.endsWith(".byteimg.com")
        || host.endsWith(".ibyteimg.com") || host.endsWith(".snssdk.com");
    } catch { return false; }
  };
  const recordMediaUrl = (value, fromVideoElement = false) => {
    const candidate = String(value || "").trim();
    if (!/^https?:\/\//i.test(candidate)) return;
    // This is Douyin's 2.6s player placeholder, not the requested work.
    if (/\/uuu_(?:264|265)\.mp4(?:$|[?#])/i.test(candidate)) return;
    if (!isDouyinMediaHost(candidate)) return;
    if (!fromVideoElement && !/(?:media-(?:video|audio)|mime[_-]?type=(?:video|audio)(?:_[a-z0-9]+)?|\/video\/|\.(?:mp4|m4v|mov|webm)(?:$|[?#])|[?&](?:video|audio)(?:=|&|$)|douyinvod)/i.test(candidate)) return;
    if (!observedMediaUrls.includes(candidate)) observedMediaUrls.push(candidate);
  };
  const pageLoadBudgetMs = Math.max(8000, Math.min(Number(timeoutMs) || 20000, 30000));
  const verificationWaitBudgetMs = 180000;
  const throwIfCancelled = () => {
    if (verificationCancelled) throw new Error("抖音安全验证已取消，本次任务未创建。");
  };

  const waitForProcessExit = process => {
    if (!process || process.exitCode !== null || process.signalCode !== null) return Promise.resolve();
    return new Promise(resolve => {
      let settled = false;
      let timer;
      const finish = () => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        resolve();
      };
      process.once("exit", finish);
      timer = setTimeout(finish, 2000);
    });
  };

  const stopBrowser = async () => {
    const activeCdp = cdp;
    const activeProcess = browserProcess;
    if (activeCdp) {
      try { await activeCdp.send("Browser.close", {}, 3000); } catch (_error) { /* The browser may already be closing. */ }
      activeCdp.close();
    }
    cdp = null;
    if (activeProcess && !activeProcess.killed && activeProcess.exitCode === null) {
      activeProcess.kill();
    }
    await waitForProcessExit(activeProcess);
    if (activeProcess && activeProcess.exitCode === null && activeProcess.signalCode === null) {
      if (process.platform === "win32" && activeProcess.pid) {
        spawnSync("taskkill", ["/PID", String(activeProcess.pid), "/T", "/F"], { windowsHide: true });
      } else {
        try { activeProcess.kill("SIGKILL"); } catch (_error) { /* Process exited between checks. */ }
      }
      await waitForProcessExit(activeProcess);
    }
    if (browserProcess === activeProcess) browserProcess = null;
  };

  const connectToTarget = async target => {
    if (!target?.webSocketDebuggerUrl) throw new Error("验证浏览器没有可连接的调试页面。");
    cdp = new LocalDevToolsSocket(target.webSocketDebuggerUrl);
    await cdp.connect(10000);
    cdp.onEvent(message => {
      if (message.method === "Network.requestWillBeSent") recordMediaUrl(message.params?.request?.url);
    });
    await cdp.send("Page.enable");
    await cdp.send("Network.enable");
    await cdp.send("Runtime.enable");
  };

  const relinkCurrentPage = async preferredUrl => {
    const target = await waitForDefaultBrowserTarget(debugPort, 5000, preferredUrl);
    cdp?.close();
    cdp = null;
    await connectToTarget(target);
    return target;
  };

  const launchBrowser = async ({ headless, hidden = false, initialUrl = "about:blank" } = {}) => {
    throwIfCancelled();
    browserLaunchError = null;
    const args = [
      "--remote-debugging-port=" + debugPort,
      "--user-data-dir=" + profileDir,
      "--no-first-run",
      "--no-default-browser-check",
      "--disable-sync",
      "--disable-gpu",
    ];
    if (headless) args.push("--headless=new");
    if (!headless && hidden) args.push("--window-position=-32000,-32000", "--window-size=1280,900");
    args.push(String(initialUrl || "about:blank"));
    browserProcess = spawn(browser.executable, args, { stdio: "ignore", windowsHide: true });
    browserProcess.once("error", error => { browserLaunchError = error; });
    let target;
    try {
      target = await waitForDefaultBrowserTarget(debugPort, 15000, initialUrl);
    } catch (error) {
      if (browserLaunchError) throw browserLaunchError;
      throw error;
    }
    if (browserLaunchError) throw browserLaunchError;
    await connectToTarget(target);
    if (!headless && initialUrl && initialUrl !== "about:blank") {
      await cdp.send("Page.navigate", { url: String(initialUrl) });
    }
  };

  const evaluate = async expression => {
    throwIfCancelled();
    if (!cdp) throw new Error("验证浏览器调试连接不可用。");
    const result = await cdp.send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true });
    if (result.exceptionDetails) {
      const detail = result.exceptionDetails;
      const reason = String(detail.exception?.description || detail.exception?.value || detail.text || "").trim();
      const location = detail.url || detail.scriptId ? ` (${detail.url || `script ${detail.scriptId || "?"}`}:${detail.lineNumber ?? "?"})` : "";
      throw new Error(reason ? `验证浏览器页面脚本执行失败：${reason}${location}` : `验证浏览器页面脚本执行失败。${location}`);
    }
    return result.result?.value;
  };
  const evaluateOnLivePage = async (expression, preferredUrl = url) => {
    try {
      return await evaluate(expression);
    } catch (error) {
      const message = String(error?.message || error);
      if (!/验证浏览器页面脚本执行失败|验证浏览器调试连接已关闭/.test(message)) throw error;
      // Navigation can destroy the execution context while the browser keeps
      // the same visible window. Reattach once to the current page target and
      // run the same read against that live document.
      await relinkCurrentPage(preferredUrl);
      // A navigation can leave the target alive while its old execution
      // context is being destroyed. Let the new document publish its
      // context before the single re-read below.
      await new Promise(resolve => setTimeout(resolve, 250));
      return evaluate(expression);
    }
  };
  const readPage = () => evaluateOnLivePage(`({
    title: String(document.title || ""),
    body: String(document.body?.innerText || "").slice(0, 1200),
    url: String(location.href || ""),
    readyState: String(document.readyState || "")
  })`);
  const isDouyinVideoPage = value => {
    try {
      const parsed = new URL(String(value || ""));
      const host = String(parsed.hostname || "").toLowerCase();
      return (host === "douyin.com" || host.endsWith(".douyin.com")
        || host === "iesdouyin.com" || host.endsWith(".iesdouyin.com"))
        && /^\/(?:video|note)\/\d+(?:\/|$)/i.test(parsed.pathname);
    } catch (_error) {
      return false;
    }
  };

  const waitForUserVerification = async (currentUrl, requireVideoPage = false) => {
    const deadline = Date.now() + verificationWaitBudgetMs;
    emitDouyinBrowserStatus(
      "challenge",
      "正在完成抖音安全验证，请稍候。",
      {
        deadlineAt: deadline,
        verificationUrl: String(currentUrl || url),
        phase: "checking_hidden_browser",
      },
    );
    await stopBrowser();
    await launchBrowser({ headless: false, hidden: true, initialUrl: String(currentUrl || url) });
    const automaticDeadline = Date.now() + 12000;
    while (Date.now() < automaticDeadline) {
      throwIfCancelled();
      try {
        const automaticState = browserPageState(await readPage());
        if (!automaticState.challenge
          && isDouyinGuestUrl(automaticState.url)
          && (!requireVideoPage || isDouyinVideoPage(automaticState.url))
          && ["interactive", "complete"].includes(automaticState.readyState)) {
          await relinkCurrentPage(automaticState.url || currentUrl || url);
          const verifiedState = browserPageState(await readPage());
          emitDouyinBrowserStatus("verified", "抖音安全验证已自动完成，正在继续读取视频资源。", {
            deadlineAt: deadline,
            verificationUrl: String(verifiedState.url || currentUrl || url),
            phase: "verified",
          });
          return verifiedState;
        }
      } catch (error) {
        if (/抖音安全验证已取消/.test(String(error?.message || error))) throw error;
      }
      await new Promise(resolve => setTimeout(resolve, 500));
    }
    await stopBrowser();
    visibleBrowserOpen = true;
    await launchBrowser({ headless: false, initialUrl: String(currentUrl || url) });
    emitDouyinBrowserStatus(
      "challenge",
      "请完成窗口中的安全验证，完成后会自动继续下载。",
      {
        deadlineAt: deadline,
        verificationUrl: String(currentUrl || url),
        phase: "awaiting_user_verification",
      },
    );
    let lastState = null;
    while (Date.now() < deadline) {
      throwIfCancelled();
      if (browserLaunchError) throw browserLaunchError;
      if (browserProcess && (browserProcess.exitCode !== null || browserProcess.signalCode !== null)) {
        throw new Error("抖音安全验证窗口已关闭，本次任务未创建。");
      }
      try {
        lastState = browserPageState(await readPage());
        if (!lastState.challenge
          && isDouyinGuestUrl(lastState.url)
          && (!requireVideoPage || isDouyinVideoPage(lastState.url))
          && ["interactive", "complete"].includes(lastState.readyState)) {
          // Completing the challenge can replace the inspected document target.
          // Reattach to the page that is actually visible before the caller
          // navigates to the requested work, otherwise Runtime.evaluate may
          // run against a destroyed execution context.
          await relinkCurrentPage(lastState.url || currentUrl || url);
          lastState = browserPageState(await readPage());
          emitDouyinBrowserStatus("verified", "抖音安全验证已完成，正在继续读取视频资源。", {
            deadlineAt: deadline,
            verificationUrl: String(lastState.url || currentUrl || url),
            phase: "verified",
          });
          return lastState;
        }
      } catch (error) {
        if (/抖音安全验证已取消|抖音安全验证窗口已关闭|验证浏览器调试连接已关闭/.test(String(error?.message || error))) {
          if (/验证浏览器调试连接已关闭/.test(String(error?.message || error))) {
            throw new Error("抖音安全验证窗口已关闭，本次任务未创建。");
          }
          throw error;
        }
        lastState = { ...(lastState || {}), error: error.message };
      }
      await new Promise(resolve => setTimeout(resolve, 500));
    }
    throw new Error("抖音安全验证超时（180秒），本次任务未创建。");
  };

  // A short-lived interstitial can publish challenge copy before Douyin
  // finishes redirecting to the actual page. Let that document settle while
  // the browser is still hidden; only a persistent challenge opens the
  // visible browser for human verification.
  const waitForChallengeToSettle = async (initialState, targetUrl, requireVideoPage = false) => {
    let state = initialState;
    const deadline = Date.now() + 30000;
    while (state?.challenge && Date.now() < deadline) {
      await new Promise(resolve => setTimeout(resolve, 250));
      state = browserPageState(await readPage());
      if (!state.challenge
        && isDouyinGuestUrl(state.url)
        && (!requireVideoPage || isDouyinVideoPage(state.url))
        && ["interactive", "complete"].includes(state.readyState)) return state;
    }
    return state;
  };

  const waitForPage = async (targetUrl, label, requireVideoPage = false, navigate = true) => {
    throwIfCancelled();
    if (!cdp) throw new Error("验证浏览器调试连接不可用。");
    if (navigate) {
      try {
        await cdp.send("Page.navigate", { url: String(targetUrl) });
      } catch (error) {
        if (!/验证浏览器调试连接已关闭/.test(String(error?.message || error))) throw error;
        // A challenge completion or cross-process navigation can replace the
        // inspected page target. Reattach to that same browser page, then issue
        // the requested navigation over the live DevTools connection.
        await relinkCurrentPage(targetUrl);
        await cdp.send("Page.navigate", { url: String(targetUrl) });
      }
    }
    let deadline = Date.now() + pageLoadBudgetMs;
    let lastState = null;
    while (Date.now() < deadline) {
      throwIfCancelled();
      try {
        lastState = browserPageState(await readPage());
        if (lastState.challenge) {
          lastState = await waitForChallengeToSettle(lastState, targetUrl, requireVideoPage);
        }
        if (lastState.challenge) {
          if (verificationShown) {
            throw new Error("抖音安全验证再次出现，本次任务已停止。");
          }
          verificationShown = true;
          await waitForUserVerification(lastState.url || targetUrl, requireVideoPage);
          lastState = browserPageState(await readPage());
        }
        if (isDouyinGuestUrl(lastState.url)
          && (!requireVideoPage || isDouyinVideoPage(lastState.url))
          && ["interactive", "complete"].includes(lastState.readyState)) return lastState;
      } catch (error) {
        if (/抖音安全验证|抖音短链没有跳到视频页/.test(String(error?.message || error))) throw error;
        lastState = { ...(lastState || {}), error: error.message };
      }
      await new Promise(resolve => setTimeout(resolve, 250));
    }
    if (requireVideoPage && isDouyinGuestUrl(lastState?.url) && !isDouyinVideoPage(lastState.url)) {
      throw new Error("抖音短链没有跳到视频页，可能链接已失效或被抖音拦截。");
    }
    throw new Error("抖音匿名网页验证超时（" + label + "）。" + (lastState?.error ? " " + lastState.error : ""));
  };

  try {
    emitDouyinBrowserStatus("opening", "正在准备下载…", {
      phase: "opening_hidden_browser",
    });
    // Open the requested short link directly.  The old homepage-first hop
    // added a full navigation before every download and did not improve the
    // anonymous media capture; the video page establishes the same cookies.
    await launchBrowser({ headless: true, initialUrl: String(url) });
    // launchBrowser already opened this exact URL. Waiting on the live target
    // avoids a second full document navigation before media extraction.
    const pageState = await waitForPage(String(url), "打开视频页面", true, false);
    emitDouyinBrowserStatus("reading", visibleBrowserOpen
      ? "验证已完成，正在读取视频信息…"
      : "正在读取视频信息…", {
      phase: "reading_media",
    });
    let media = null;
    const deadline = Date.now() + pageLoadBudgetMs;
    while (Date.now() < deadline) {
      throwIfCancelled();
      media = await evaluateOnLivePage(`(() => {
        const urls = [];
          const add = (value, fromVideoElement = false) => {
            const candidate = String(value || "").trim();
            if (!/^https?:\\/\\//i.test(candidate)) return;
            if (/\\/uuu_(?:264|265)\\.mp4(?:$|[?#])/i.test(candidate)) return;
          if (!fromVideoElement && !/(?:media-(?:video|audio)|mime[_-]?type=(?:video|audio)(?:_[a-z0-9]+)?|\\/video\\/|\\.(?:mp4|m4v|mov|webm)(?:$|[?#])|[?&](?:video|audio)(?:=|&|$)|douyinvod)/i.test(candidate)) return;
          if (!urls.includes(candidate)) urls.push(candidate);
        };
        for (const video of document.querySelectorAll("video")) {
          video.muted = true;
          video.setAttribute("muted", "");
          video.pause();
          add(video.currentSrc || video.src, true);
          for (const source of video.querySelectorAll("source")) add(source.src, true);
        }
        for (const entry of performance.getEntriesByType("resource")) {
          const candidate = String(entry && entry.name || "");
          if (candidate && /douyinvod|douyinpic|douyinstatic|byteimg|ibyteimg|snssdk/i.test(candidate)
            && /(?:media-(?:video|audio)|mime[_-]?type=(?:video|audio)(?:_[a-z0-9]+)?|\\/video\\/|\\.(?:mp4|m4v|mov|webm)(?:$|[?#])|[?&](?:video|audio)(?:=|&|$)|douyinvod)/i.test(candidate)) add(candidate);
        }
        const video = document.querySelector("video");
        return {
          urls,
          title: String(document.title || "").replace(/\s+-\s+抖音\s*$/i, "").trim(),
          width: Number(video && video.videoWidth || 0) || 0,
          height: Number(video && video.videoHeight || 0) || 0,
          durationMs: Number.isFinite(Number(video?.duration)) ? Math.round(Number(video.duration) * 1000) : 0,
        };
      })`);
      media = {
        ...(media || {}),
        urls: [...observedMediaUrls, ...(Array.isArray(media?.urls) ? media.urls : [])]
          .filter((value, index, values) => values.indexOf(value) === index),
      };
      if (media.urls.length) break;
      await new Promise(resolve => setTimeout(resolve, 300));
    }
    if (!media || !Array.isArray(media.urls) || !media.urls.length) {
      throw new Error("抖音验证已完成，但未能读取到可下载的视频资源。");
    }
    const cookies = await cdp.send("Network.getAllCookies");
    const cookieHeader = cookieHeaderFromElectronCookies(cookies.cookies || []);
    const userAgent = String(await evaluateOnLivePage("navigator.userAgent", pageState.url || url) || "").trim();
    if (!userAgent) throw new Error("验证浏览器没有返回有效的浏览器标识。");
    const pageUrl = String(pageState.url || await evaluateOnLivePage("location.href", url) || "");
    const awemeId = pageUrl.match(/\/(?:video|note)\/(\d+)/i)?.[1]
      || String(url).match(/\/(?:video|note)\/(\d+)/i)?.[1] || "";
    emitDouyinBrowserStatus("captured", "视频信息已就绪，正在开始下载。", {
      phase: "captured_media",
    });
    return {
      cookieHeader,
      pageUrl,
      userAgent,
      awemeId,
      mediaUrls: media.urls.slice(0, 12),
      capturedPath: "",
      title: String(media.title || "").slice(0, 500),
      width: Number(media.width) || 0,
      height: Number(media.height) || 0,
      durationMs: Number(media.durationMs) || 0,
      browserCaptureElapsedMs: Math.max(0, Date.now() - captureStartedAt),
    };
  } catch (error) {
    emitDouyinBrowserStatus("failed", error?.message || "下载验证失败。", {
      phase: "failed",
    });
    throw error;
  } finally {
    if (activeDouyinVerificationCancel === cancelVerification) activeDouyinVerificationCancel = null;
    await stopBrowser();
    try { fs.rmSync(profileDir, { recursive: true, force: true }); } catch (_error) { /* Browser owns a short-lived lock. */ }
  }
}


function normalizeBrowserOverlayNodeId(value = "") {
  const nodeId = String(value || "").trim();
  if (!nodeId || nodeId.length > 160 || /[\x00-\x1F\x7F]/.test(nodeId)) return "";
  return nodeId;
}

function browserOverlayPartition(nodeId) {
  const safe = nodeId.replace(/[^a-zA-Z0-9_-]/g, "").slice(0, 80)
    || crypto.createHash("sha256").update(nodeId).digest("hex").slice(0, 16);
  return `persist:shuying-magine-browser-${safe}`;
}

function sanitizeBrowserOverlayBounds(bounds = {}, win = mainWindow) {
  if (!win || win.isDestroyed()) return null;
  const content = win.getContentBounds();
  const x = Math.round(Number(bounds.x));
  const y = Math.round(Number(bounds.y));
  const width = Math.round(Number(bounds.width));
  const height = Math.round(Number(bounds.height));
  if (![x, y, width, height].every(Number.isFinite) || width < 24 || height < 24) return null;
  const left = Math.max(0, Math.min(x, content.width));
  const top = Math.max(0, Math.min(y, content.height));
  const right = Math.max(left, Math.min(x + width, content.width));
  const bottom = Math.max(top, Math.min(y + height, content.height));
  if (right - left < 24 || bottom - top < 24) return null;
  return { x: left, y: top, width: right - left, height: bottom - top };
}

function browserOverlayState(entry) {
  const webContents = entry?.view?.webContents;
  if (!entry || !webContents || webContents.isDestroyed()) {
    return { visible: false, url: "", loading: false, canGoBack: false, canGoForward: false };
  }
  let url = entry.url || "";
  let canGoBack = false;
  let canGoForward = false;
  try {
    url = webContents.getURL() || url;
    canGoBack = webContents.canGoBack();
    canGoForward = webContents.canGoForward();
  } catch (_error) {
    // The guest can be closing while the renderer asks for the latest state.
  }
  return {
    visible: Boolean(entry.visible),
    url,
    loading: Boolean(entry.loading),
    canGoBack,
    canGoForward,
  };
}

function attachBrowserOverlayEvents(entry) {
  const webContents = entry.view.webContents;
  webContents.setWindowOpenHandler(({ url }) => {
    if (isSafeBrowserUrl(url)) {
      entry.requestedUrl = url;
      entry.url = url;
      void webContents.loadURL(url).catch(error => {
        writeStartupDiagnostic("browser overlay popup navigation failed", error, { url });
      });
    }
    return { action: "deny" };
  });
  webContents.on("will-navigate", (event, targetUrl) => {
    if (isSafeBrowserUrl(targetUrl)) return;
    event.preventDefault();
  });
  webContents.on("did-start-loading", () => {
    entry.loading = true;
  });
  webContents.on("did-stop-loading", () => {
    entry.loading = false;
    entry.url = webContents.getURL() || entry.url;
  });
  webContents.on("did-navigate", (_event, targetUrl) => {
    if (isSafeBrowserUrl(targetUrl)) {
      entry.url = targetUrl;
      entry.requestedUrl = targetUrl;
    }
  });
  webContents.on("did-navigate-in-page", (_event, targetUrl) => {
    if (isSafeBrowserUrl(targetUrl)) {
      entry.url = targetUrl;
      entry.requestedUrl = targetUrl;
    }
  });
  webContents.on("did-fail-load", (_event, code, description, targetUrl, isMainFrame) => {
    if (!isMainFrame || code === -3) return;
    entry.loading = false;
    writeStartupDiagnostic("browser overlay page load failed", new Error(`${code} ${description}`), { url: targetUrl });
  });
}

function ensureBrowserOverlayView(nodeId) {
  const existing = magineBrowserOverlayViews.get(nodeId);
  if (existing?.view?.webContents && !existing.view.webContents.isDestroyed()) return existing;
  if (!mainWindow || mainWindow.isDestroyed()) throw new Error("Main window is not available.");
  if (typeof WebContentsView !== "function") throw new Error("Electron WebContentsView is not available.");
  const view = new WebContentsView({
    webPreferences: {
      partition: browserOverlayPartition(nodeId),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      webSecurity: true,
      allowRunningInsecureContent: false,
      navigateOnDragDrop: false,
    },
  });
  view.setBackgroundColor("#ffffff");
  view.setVisible(false);
  const entry = {
    nodeId,
    view,
    visible: false,
    loading: false,
    url: "",
    requestedUrl: "",
    bounds: null,
  };
  attachBrowserOverlayEvents(entry);
  mainWindow.contentView.addChildView(view);
  magineBrowserOverlayViews.set(nodeId, entry);
  return entry;
}

function hideBrowserOverlay(nodeId) {
  const normalized = normalizeBrowserOverlayNodeId(nodeId);
  const entry = normalized ? magineBrowserOverlayViews.get(normalized) : null;
  if (!entry) return { visible: false };
  entry.visible = false;
  try {
    entry.view.setVisible(false);
  } catch (_error) {
    // The view may already be detached during app shutdown.
  }
  return browserOverlayState(entry);
}

function hideAllBrowserOverlays() {
  for (const nodeId of magineBrowserOverlayViews.keys()) {
    hideBrowserOverlay(nodeId);
  }
  return { visible: false };
}

function disposeAllBrowserOverlays() {
  for (const entry of magineBrowserOverlayViews.values()) {
    try {
      if (mainWindow && !mainWindow.isDestroyed()) mainWindow.contentView.removeChildView(entry.view);
      if (entry.view?.webContents && !entry.view.webContents.isDestroyed()) {
        entry.view.webContents.close({ waitForBeforeUnload: false });
      }
    } catch (_error) {
      // Shutdown cleanup should never mask the original app lifecycle event.
    }
  }
  magineBrowserOverlayViews.clear();
}

function loadBrowserOverlayUrl(entry, url) {
  if (!isSafeBrowserUrl(url)) throw new Error("浏览器节点只允许打开 http/https 网页。");
  if (entry.requestedUrl === url) return;
  entry.requestedUrl = url;
  entry.url = url;
  entry.loading = true;
  void entry.view.webContents.loadURL(url).catch(error => {
    entry.loading = false;
    writeStartupDiagnostic("browser overlay navigation failed", error, { url });
  });
}

function updateBrowserOverlay(payload = {}) {
  const nodeId = normalizeBrowserOverlayNodeId(payload.nodeId);
  if (!nodeId) throw new Error("浏览器节点缺少有效节点 ID。");
  if (payload.visible === false) return hideBrowserOverlay(nodeId);
  const bounds = sanitizeBrowserOverlayBounds(payload.bounds);
  if (!bounds) return hideBrowserOverlay(nodeId);
  const url = String(payload.url || "");
  const entry = ensureBrowserOverlayView(nodeId);
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.contentView.addChildView(entry.view);
  }
  entry.bounds = bounds;
  entry.visible = true;
  entry.view.setBounds(bounds);
  entry.view.setVisible(true);
  if (url) loadBrowserOverlayUrl(entry, url);
  return browserOverlayState(entry);
}

function runBrowserOverlayCommand(payload = {}) {
  const nodeId = normalizeBrowserOverlayNodeId(payload.nodeId);
  if (!nodeId) throw new Error("浏览器节点缺少有效节点 ID。");
  const entry = ensureBrowserOverlayView(nodeId);
  const command = String(payload.command || "").trim();
  const webContents = entry.view.webContents;
  if (command === "navigate") {
    loadBrowserOverlayUrl(entry, String(payload.value || payload.url || ""));
  } else if (command === "reload") {
    webContents.reload();
  } else if (command === "back") {
    if (webContents.canGoBack()) webContents.goBack();
  } else if (command === "forward") {
    if (webContents.canGoForward()) webContents.goForward();
  } else if (command === "openExternal") {
    void openExternalUrl(payload.value || entry.url || webContents.getURL()).catch(error => {
      writeStartupDiagnostic("browser overlay external open failed", error);
    });
  } else {
    throw new Error("未知的浏览器节点命令。");
  }
  return browserOverlayState(entry);
}

function assertTrustedRendererEvent(event) {
  if (!mainWindow || mainWindow.isDestroyed() || event.sender !== mainWindow.webContents) {
    throw new Error("Untrusted renderer.");
  }
}

const DEFAULT_UPDATE_SETTINGS = {
  updateSettingsVersion: UPDATE_SETTINGS_VERSION,
  endpoint: sanitizeUpdateEndpoint(PACKAGED_UPDATE_CONFIG.endpoint),
  channel: PACKAGED_UPDATE_CONFIG.channel,
  autoCheck: true,
  startupNotify: true,
  // Kept only to safely migrate older settings files. Updates are always optional.
  forceUpdate: false,
  backgroundDownload: true,
  lastChecked: "",
  snoozedVersion: "",
  snoozeUntil: "",
  manifestEtag: "",
  manifestEndpoint: "",
  lastResult: null,
};

function userLogPath() {
  const dir = PORTABLE_LAYOUT.logs;
  fs.mkdirSync(dir, { recursive: true });
  return path.join(dir, "python-bridge.log");
}

function updateSettingsPath() {
  const dir = path.join(PORTABLE_LAYOUT.data, "config");
  fs.mkdirSync(dir, { recursive: true });
  return path.join(dir, "update-settings.json");
}

function updateStoragePath(...segments) {
  return path.join(PACKAGE_ROOT_DIR, "updates", ...segments);
}

function updateStorageDir(...segments) {
  const dir = updateStoragePath(...segments);
  try {
    fs.mkdirSync(dir, { recursive: true });
  } catch (error) {
    throw new Error(`安装目录更新工作区不可写：${dir}。请确认软件已完整解压到可写目录，或使用管理员权限后重试。${error?.message ? ` (${error.message})` : ""}`);
  }
  return dir;
}

function updateDownloadDirPath() {
  return updateStoragePath("packages");
}

function updateDownloadDir() {
  return updateStorageDir("packages");
}

function isManagedUpdatePackagePath(candidate = "") {
  try {
    return Boolean(candidate && isPathInsideDir(updateDownloadDirPath(), localUpdatePackagePath(candidate)));
  } catch (_error) {
    return false;
  }
}

function sanitizeManagedUpdatePackageState(result = null) {
  if (!result || typeof result !== "object") return result;
  const candidate = String(result.backgroundPackagePath || "").trim();
  if (!candidate) return result;
  if (isManagedUpdatePackagePath(candidate)) return result;
  return {
    ...result,
    backgroundDownloadStatus: "",
    backgroundPackagePath: "",
    backgroundDownloadedAt: "",
    backgroundSha256Verified: false,
    backgroundSha256: "",
  };
}

function normalizeVersion(version) {
  return String(version || "")
    .trim()
    .replace(/^v/i, "")
    .split(/[.+-]/)
    .map(part => Number.parseInt(part, 10))
    .map(part => (Number.isFinite(part) ? part : 0));
}

function compareVersions(left, right) {
  const a = normalizeVersion(left);
  const b = normalizeVersion(right);
  const length = Math.max(a.length, b.length, 3);
  for (let index = 0; index < length; index += 1) {
    const diff = (a[index] || 0) - (b[index] || 0);
    if (diff > 0) return 1;
    if (diff < 0) return -1;
  }
  return 0;
}

const SUBTITLE_RUNTIME_REPAIR_REQUIRED_FILES = Object.freeze([
  // The 0.3.11 defective package can contain every native OCR dependency
  // while still missing the Python DirectML speaker runner.  Keep that file
  // in the local repair probe so a same-version runtime patch is selectable.
  "resources/b/subtitle_speaker_directml.pyc",
  "resources/b/r/python/python.exe",
  "resources/b/r/python/python3.dll",
  "resources/b/r/python/python314.dll",
  "resources/b/r/python/DLLs/_ssl.pyd",
  "resources/b/r/python/DLLs/_hashlib.pyd",
  "resources/b/r/resources/extra_resources/ffmpeg/ffmpeg.exe",
  "resources/b/r/resources/extra_resources/ffmpeg/ffprobe.exe",
  "resources/b/r/resources/extra_resources/subocr/subocr.dll",
  "resources/b/r/subocr/subocr.dll",
  "resources/b/r/subocr/alg-resources/models/PP-OCRv6_rec_small.onnx",
  "resources/b/r/subocr/alg-resources/models/PP-OCRv6_rec_small.LICENSE.txt",
  "resources/b/r/deps/vendor_onnxruntime_directml/onnxruntime/capi/DirectML.dll",
  "resources/b/r/deps/vendor_onnxruntime_directml/onnxruntime/capi/onnxruntime.dll",
]);

let subtitleRuntimeRepairStateCache = null;
let speakerDiarizationRuntimeRepairStateCache = null;

function updatePackageProfile(pkg = {}) {
  return String(pkg.profile || pkg.patchProfile || pkg.patch_profile || "").trim().toLowerCase();
}

function updateConditionFlagEnabled(value) {
  if (typeof value === "string") return /^(1|true|yes|required|mandatory|repair)$/i.test(value.trim());
  return Boolean(value);
}

function updatePackageRequiresMissingSubtitleRuntime(pkg = {}) {
  const profile = updatePackageProfile(pkg).replace(/_/g, "-");
  return profile === "subtitle-runtime-repair"
    || [
      "requiresMissingSubtitleRuntime",
      "requires_missing_subtitle_runtime",
      "missingSubtitleRuntime",
      "missing_subtitle_runtime",
      "subtitleRuntimeRepair",
      "subtitle_runtime_repair",
    ].some(key => updateConditionFlagEnabled(pkg[key]));
}

function updatePackageRequiresMissingSpeakerDiarizationRuntime(pkg = {}) {
  const profile = updatePackageProfile(pkg).replace(/_/g, "-");
  return profile === "speaker-diarization-runtime-repair"
    || [
      "requiresMissingSpeakerDiarizationRuntime",
      "requires_missing_speaker_diarization_runtime",
      "missingSpeakerDiarizationRuntime",
      "missing_speaker_diarization_runtime",
      "speakerDiarizationRuntimeRepair",
      "speaker_diarization_runtime_repair",
    ].some(key => updateConditionFlagEnabled(pkg[key]));
}

function updatePackageRequiresRuntimeIntegrityRepair(pkg = {}) {
  const profile = updatePackageProfile(pkg).replace(/_/g, "-");
  return profile === "runtime-integrity-repair"
    || profile === "integrity-repair"
    || [
      "requiresRuntimeIntegrityRepair",
      "requires_runtime_integrity_repair",
      "runtimeIntegrityRepair",
      "runtime_integrity_repair",
      "integrityRepair",
      "integrity_repair",
    ].some(key => updateConditionFlagEnabled(pkg[key]));
}

function runtimeIntegrityRepairRequired() {
  return typeof runtimeIntegrityRepairState !== "undefined"
    && Boolean(runtimeIntegrityRepairState && runtimeIntegrityRepairState.required);
}

function subtitleRuntimeRepairProbeRoot() {
  if (typeof completePatchableRuntimeRoot === "function") {
    const completeRoot = completePatchableRuntimeRoot();
    if (completeRoot) return completeRoot;
  }
  if (typeof bundledAppRuntimeRoot === "function") {
    const bundledRoot = bundledAppRuntimeRoot();
    if (bundledRoot) return bundledRoot;
  }
  if (typeof PACKAGE_ROOT_DIR !== "undefined" && PACKAGE_ROOT_DIR) return PACKAGE_ROOT_DIR;
  return "";
}

function subtitleRuntimeFileExists(filePath) {
  try {
    return Boolean(
      typeof fs !== "undefined"
      && typeof fs.statSync === "function"
      && fs.statSync(filePath).isFile()
    );
  } catch (_error) {
    return false;
  }
}

function subtitleRuntimeRepairState(runtimeRoot = "") {
  const root = runtimeRoot || subtitleRuntimeRepairProbeRoot();
  if (!root || typeof path === "undefined" || typeof fs === "undefined") {
    return { checked: false, required: false, root: "", missing: [] };
  }
  const normalizedRoot = path.resolve(root);
  if (!runtimeRoot && subtitleRuntimeRepairStateCache?.root === normalizedRoot) {
    return subtitleRuntimeRepairStateCache;
  }
  if (!subtitleRuntimeFileExists(path.join(normalizedRoot, "resources", "app.asar"))) {
    const state = { checked: false, required: false, root: normalizedRoot, missing: [] };
    if (!runtimeRoot) subtitleRuntimeRepairStateCache = state;
    return state;
  }
  const missing = SUBTITLE_RUNTIME_REPAIR_REQUIRED_FILES.filter(relative => (
    !subtitleRuntimeFileExists(path.join(normalizedRoot, ...relative.split("/")))
  ));
  const state = {
    checked: true,
    required: missing.length > 0,
    root: normalizedRoot,
    missing,
  };
  if (!runtimeRoot) subtitleRuntimeRepairStateCache = state;
  return state;
}

function subtitleRuntimeRepairRequired(runtimeRoot = "") {
  return subtitleRuntimeRepairState(runtimeRoot).required;
}

function runtimeProbeSha256(filePath) {
  const hash = crypto.createHash("sha256");
  hash.update(fs.readFileSync(filePath));
  return hash.digest("hex");
}

function speakerDiarizationRuntimeRepairState(runtimeRoot = "") {
  const root = runtimeRoot || subtitleRuntimeRepairProbeRoot();
  if (!root || typeof path === "undefined" || typeof fs === "undefined") {
    return { checked: false, required: false, root: "", missing: [] };
  }
  const normalizedRoot = path.resolve(root);
  if (!runtimeRoot && speakerDiarizationRuntimeRepairStateCache?.root === normalizedRoot) {
    return speakerDiarizationRuntimeRepairStateCache;
  }
  if (!subtitleRuntimeFileExists(path.join(normalizedRoot, "resources", "app.asar"))) {
    const state = { checked: false, required: false, root: normalizedRoot, missing: [] };
    if (!runtimeRoot) speakerDiarizationRuntimeRepairStateCache = state;
    return state;
  }
  const resourceRoot = path.join(
    normalizedRoot,
    "resources",
    "b",
    "r",
    "resources",
    "extra_resources",
    "speaker_diarization",
  );
  const manifestPath = path.join(resourceRoot, "manifest.json");
  const missing = [];
  try {
    if (!subtitleRuntimeFileExists(manifestPath)) {
      missing.push("resources/b/r/resources/extra_resources/speaker_diarization/manifest.json");
    } else {
      const manifest = JSON.parse(fs.readFileSync(manifestPath, "utf8"));
      const keys = [
        "executable",
        "segmentation_model",
        "embedding_model",
        ...(
          Array.isArray(manifest.required_runtime_files)
            ? manifest.required_runtime_files.map(item => String(item || ""))
            : []
        ),
      ].filter(Boolean);
      for (const key of keys) {
        const spec = manifest.files && typeof manifest.files === "object" ? manifest.files[key] : null;
        const relative = String(spec?.path || "").trim();
        const expectedSize = Number(spec?.size || 0);
        const expectedSha256 = String(spec?.sha256 || "").trim().toLowerCase();
        if (!relative || !expectedSize || !/^[a-f0-9]{64}$/i.test(expectedSha256)) {
          missing.push(`manifest:${key}`);
          continue;
        }
        const filePath = path.resolve(resourceRoot, ...relative.split(/[\\/]+/));
        if (!filePath.startsWith(path.resolve(resourceRoot) + path.sep)) {
          missing.push(relative);
          continue;
        }
        if (!subtitleRuntimeFileExists(filePath)) {
          missing.push(relative);
          continue;
        }
        const stat = fs.statSync(filePath);
        if (stat.size !== expectedSize || runtimeProbeSha256(filePath) !== expectedSha256) {
          missing.push(relative);
        }
      }
    }
  } catch (_error) {
    missing.push("resources/b/r/resources/extra_resources/speaker_diarization/manifest.json");
  }
  const state = {
    checked: true,
    required: missing.length > 0,
    root: normalizedRoot,
    missing,
  };
  if (!runtimeRoot) speakerDiarizationRuntimeRepairStateCache = state;
  return state;
}

function speakerDiarizationRuntimeRepairRequired(runtimeRoot = "") {
  return speakerDiarizationRuntimeRepairState(runtimeRoot).required;
}

function updatePackageMatchesRuntimeConditions(pkg = {}) {
  if (updatePackageRequiresMissingSubtitleRuntime(pkg) && !subtitleRuntimeRepairRequired()) return false;
  if (
    updatePackageRequiresMissingSpeakerDiarizationRuntime(pkg)
    && !speakerDiarizationRuntimeRepairRequired()
  ) return false;
  if (updatePackageRequiresRuntimeIntegrityRepair(pkg) && !runtimeIntegrityRepairRequired()) return false;
  return true;
}

function sameVersionRepairPackageApplies(pkg = {}) {
  if (!updatePackageRepairFlagEnabled(pkg)) return false;
  // A same-version repair cannot become "installed" through version
  // comparison. It must carry an explicit local condition, otherwise cached
  // 304 results can keep advertising an already-applied package forever.
  if (
    !updatePackageRequiresMissingSubtitleRuntime(pkg)
    && !updatePackageRequiresMissingSpeakerDiarizationRuntime(pkg)
    && !updatePackageRequiresRuntimeIntegrityRepair(pkg)
  ) return false;
  return updatePackageMatchesRuntimeConditions(pkg);
}

function updatePackagePreferenceScore(pkg = {}) {
  let score = 0;
  if (subtitleRuntimeRepairRequired() && updatePackageRequiresMissingSubtitleRuntime(pkg)) score += 100;
  if (
    speakerDiarizationRuntimeRepairRequired()
    && updatePackageRequiresMissingSpeakerDiarizationRuntime(pkg)
  ) score += 100;
  if (runtimeIntegrityRepairRequired() && updatePackageRequiresRuntimeIntegrityRepair(pkg)) score += 100;
  return score;
}

function sortUpdatePackagesByPreference(left, right) {
  const scoreDiff = updatePackagePreferenceScore(right) - updatePackagePreferenceScore(left);
  if (scoreDiff) return scoreDiff;
  return compareVersions(updatePatchTargetVersion(right, ""), updatePatchTargetVersion(left, ""));
}

function reconcileUpdateResultForCurrentVersion(result = null) {
  result = sanitizeManagedUpdatePackageState(result);
  if (!result || typeof result !== "object") return result;
  if (String(result.backgroundDownloadStatus || "").trim() === "downloading") {
    // A renderer process cannot resume an in-flight stream after it closes.
    // Do not let this transient state survive a restart and permanently
    // disable the update button; the user needs a retryable state instead.
    result = {
      ...result,
      backgroundDownloadStatus: "error",
      backgroundPackagePath: "",
      backgroundDownloadedAt: "",
      backgroundSha256Verified: false,
      backgroundSha256: "",
      backgroundError: String(result.backgroundError || "上次后台下载未完成，请重新下载更新包。"),
    };
  }
  const latestVersion = String(result.latestVersion || result.packageToVersion || "").trim();
  if (!latestVersion) return result;

  const updateAvailable = compareVersions(latestVersion, APP_VERSION) > 0;
  if (updateAvailable) {
    const urgentUpdate = Boolean(result.urgentUpdate || result.forcePrompt);
    return {
      ...result,
      status: result.status === "latest" ? "available" : (result.status || "available"),
      updateAvailable: true,
      urgentUpdate,
      forcePrompt: urgentUpdate,
      forceRequired: false,
      minRequiredVersion: "",
      checkedAppVersion: APP_VERSION,
    };
  }

  const sameVersionRepair = Boolean(
    result.downloadUrl
    && sameVersionRepairPackageApplies(result)
    && compareVersions(latestVersion, APP_VERSION) === 0
  );
  if (sameVersionRepair) {
    return {
      ...result,
      status: "available",
      updateAvailable: true,
      repairUpdate: true,
      sameVersionRepair: true,
      checkedAppVersion: APP_VERSION,
    };
  }

  // Update results survive an in-place upgrade in the per-user settings file.
  // Never let a result calculated by an older binary advertise or install a
  // package whose target is equal to (or older than) the running version.
  return {
    ...result,
    status: "latest",
    updateAvailable: false,
    repairUpdate: false,
    sameVersionRepair: false,
    forceRequired: false,
    urgentUpdate: false,
    forcePrompt: false,
    updateSize: "",
    downloadUrl: "",
    packageKind: "",
    packageLabel: "",
    packageFromVersion: "",
    packageToVersion: "",
    packageSha256: "",
    packageSizeBytes: 0,
    packageProfile: "",
    requiresMissingSubtitleRuntime: false,
    requiresMissingSpeakerDiarizationRuntime: false,
    requiresRuntimeIntegrityRepair: false,
    backgroundDownloadStatus: "",
    backgroundPackagePath: "",
    backgroundDownloadedAt: "",
    backgroundSha256Verified: false,
    backgroundSha256: "",
    backgroundError: "",
    checkedAppVersion: APP_VERSION,
  };
}

function isLegacySmokeUpdateResult(result = null) {
  if (!result || typeof result !== "object") return false;
  const latestVersion = String(result.latestVersion || result.packageToVersion || "")
    .trim()
    .replace(/^v/i, "");
  return latestVersion === "99.99.99";
}

function sanitizeLegacySmokeUpdateSettings(settings = {}) {
  if (!settings || typeof settings !== "object" || !isLegacySmokeUpdateResult(settings.lastResult)) {
    return settings;
  }
  const snoozedVersion = String(settings.snoozedVersion || "").trim().replace(/^v/i, "");
  return {
    ...settings,
    lastResult: null,
    manifestEtag: "",
    manifestEndpoint: "",
    snoozedVersion: snoozedVersion === "99.99.99" ? "" : settings.snoozedVersion,
    snoozeUntil: snoozedVersion === "99.99.99" ? "" : settings.snoozeUntil,
  };
}

function readUpdateSettings() {
  try {
    const raw = fs.readFileSync(updateSettingsPath(), "utf8");
    const parsed = JSON.parse(raw);
    const next = { ...DEFAULT_UPDATE_SETTINGS, ...(parsed && typeof parsed === "object" ? parsed : {}) };
    const settingsVersion = Number(parsed?.updateSettingsVersion || parsed?.settingsVersion || 0);
    if (settingsVersion < 3) {
      next.backgroundDownload = true;
    }
    // Versions before the optional-update policy may have persisted a local
    // forced-update preference. Never carry that preference forward.
    next.forceUpdate = false;
    next.updateSettingsVersion = UPDATE_SETTINGS_VERSION;
    next.endpoint = sanitizeUpdateEndpoint(next.endpoint);
    if (!String(next.channel || "").trim()) next.channel = DEFAULT_UPDATE_SETTINGS.channel;
    next.lastResult = reconcileUpdateResultForCurrentVersion(next.lastResult);
    return sanitizeLegacySmokeUpdateSettings(next);
  } catch (_error) {
    return { ...DEFAULT_UPDATE_SETTINGS };
  }
}

function writeUpdateSettings(settings) {
  const next = { ...DEFAULT_UPDATE_SETTINGS, ...(settings || {}) };
  next.updateSettingsVersion = UPDATE_SETTINGS_VERSION;
  next.forceUpdate = false;
  next.endpoint = sanitizeUpdateEndpoint(next.endpoint);
  if (!String(next.channel || "").trim()) next.channel = DEFAULT_UPDATE_SETTINGS.channel;
  next.lastResult = reconcileUpdateResultForCurrentVersion(next.lastResult);
  const sanitized = sanitizeLegacySmokeUpdateSettings(next);
  fs.writeFileSync(updateSettingsPath(), JSON.stringify(sanitized, null, 2), "utf8");
  return sanitized;
}

function publicUpdateSettings(settings) {
  return {
    endpoint: String(settings.endpoint || ""),
    channel: String(settings.channel || "stable"),
    autoCheck: Boolean(settings.autoCheck),
    startupNotify: Boolean(settings.startupNotify),
    forceUpdate: false,
    backgroundDownload: Boolean(settings.backgroundDownload),
    lastChecked: String(settings.lastChecked || ""),
    snoozedVersion: String(settings.snoozedVersion || ""),
    snoozeUntil: String(settings.snoozeUntil || ""),
  };
}

function versionLabel(version) {
  const normalized = String(version || "").trim();
  if (!normalized) return "";
  return normalized.toLowerCase().startsWith("v") ? normalized : `v${normalized}`;
}

function updatePackageUrl(pkg = {}) {
  return String(pkg.url || pkg.downloadUrl || pkg.download_url || pkg.installerUrl || pkg.installer_url || "").trim();
}

function updatePackageSize(pkg = {}) {
  return String(pkg.size || pkg.updateSize || pkg.update_size || "").trim();
}

function updatePackageSizeBytes(pkg = {}) {
  const value = Number(pkg.sizeBytes ?? pkg.size_bytes ?? pkg.bytes ?? 0);
  return Number.isFinite(value) && value > 0 ? value : 0;
}

function normalizeUpdatePackage(pkg = {}, defaults = {}) {
  const packageKind = String(pkg.kind || pkg.type || defaults.kind || "full").trim() || "full";
  const fromVersion = String(pkg.from || pkg.fromVersion || pkg.from_version || defaults.fromVersion || "").trim();
  const toVersion = String(pkg.to || pkg.toVersion || pkg.to_version || defaults.toVersion || "").trim();
  const chain = Array.isArray(defaults.chain) ? defaults.chain : Array.isArray(pkg.chain) ? pkg.chain : [];
  const repairUpdate = Boolean(defaults.repairUpdate || updatePackageRepairFlagEnabled(pkg));
  const packageProfile = updatePackageProfile(pkg);
  const requiresMissingSubtitleRuntime = updatePackageRequiresMissingSubtitleRuntime(pkg);
  const requiresMissingSpeakerDiarizationRuntime = updatePackageRequiresMissingSpeakerDiarizationRuntime(pkg);
  const requiresRuntimeIntegrityRepair = updatePackageRequiresRuntimeIntegrityRepair(pkg);
  return {
    packageKind,
    packageLabel: String(pkg.label || defaults.label || (packageKind === "patch" ? "更新包" : "完整安装包")),
    packageProfile,
    fromVersion: fromVersion ? versionLabel(fromVersion) : "",
    toVersion: toVersion ? versionLabel(toVersion) : "",
    downloadUrl: updatePackageUrl(pkg),
    updateSize: updatePackageSize(pkg),
    sizeBytes: updatePackageSizeBytes(pkg),
    sha256: String(pkg.sha256 || pkg.hash || "").trim(),
    updateChain: chain,
    updateChainStep: Number(defaults.chainStep || pkg.chainStep || 0),
    updateChainTotal: Number(defaults.chainTotal || pkg.chainTotal || chain.length || 0),
    updateFinalVersion: String(defaults.finalVersion || pkg.finalVersion || defaults.toVersion || toVersion || "").trim(),
    repairUpdate,
    sameVersionRepair: repairUpdate && compareVersions(toVersion || defaults.toVersion || "", APP_VERSION) === 0,
    requiresMissingSubtitleRuntime,
    requiresMissingSpeakerDiarizationRuntime,
    requiresRuntimeIntegrityRepair,
  };
}

function versionInList(version, values) {
  const items = Array.isArray(values) ? values : String(values || "").split(/[|;,]/);
  return items.some(item => compareVersions(item, version) === 0);
}

function patchMatchesCurrentVersion(patch, latest) {
  return patchMatchesSourceVersion(patch, APP_VERSION, latest, { requireLatestTarget: true });
}

function updatePatchTargetVersion(patch, latest = "") {
  return String(patch.to || patch.toVersion || patch.to_version || latest || "").trim();
}

function patchSourceValues(patch) {
  return patch.fromVersions || patch.from_versions || patch.from || patch.fromVersion || patch.from_version;
}

function patchMatchesSourceVersion(patch, sourceVersion, latest, options = {}) {
  const current = String(sourceVersion || "").trim();
  const patchTo = updatePatchTargetVersion(patch, latest);
  if (!current || !patchTo) return false;
  if (options.requireLatestTarget && compareVersions(patchTo, latest) !== 0) return false;
  const targetComparison = compareVersions(patchTo, current);
  if (targetComparison < 0) return false;
  if (targetComparison === 0 && !updatePackageRepairFlagEnabled(patch)) return false;
  if (latest && compareVersions(patchTo, latest) > 0) return false;
  const fromValues = patchSourceValues(patch);
  if (fromValues && versionInList(current, fromValues)) return true;
  const minFrom = String(patch.minFromVersion || patch.min_from_version || "").trim();
  const maxFrom = String(patch.maxFromVersion || patch.max_from_version || "").trim();
  if (minFrom || maxFrom) {
    const aboveMin = !minFrom || compareVersions(current, minFrom) >= 0;
    const belowMax = !maxFrom || compareVersions(current, maxFrom) <= 0;
    return aboveMin && belowMax && compareVersions(current, latest) < 0;
  }
  return false;
}

function findSameVersionRepairPatch(patchList, latest) {
  const target = String(latest || APP_VERSION || "").trim();
  if (!target || compareVersions(target, APP_VERSION) !== 0) return null;
  return patchList
    .filter(item => (
      updatePackageUrl(item)
      && sameVersionRepairPackageApplies(item)
      && patchMatchesSourceVersion(item, APP_VERSION, target, { requireLatestTarget: true })
    ))
    .sort(sortUpdatePackagesByPreference)[0] || null;
}

function findChainedUpdatePatch(patchList, latest) {
  const start = String(APP_VERSION || "").trim();
  const target = String(latest || "").trim();
  if (!start || !target || compareVersions(target, start) <= 0) return null;
  const queue = [start];
  const visited = new Set([start.toLowerCase()]);
  const previous = new Map();
  while (queue.length) {
    const source = queue.shift();
    const edges = patchList
      .filter(item => updatePackageUrl(item) && updatePackageMatchesRuntimeConditions(item) && patchMatchesSourceVersion(item, source, target))
      .sort(sortUpdatePackagesByPreference);
    for (const patch of edges) {
      const next = updatePatchTargetVersion(patch, target);
      const key = next.toLowerCase();
      if (visited.has(key)) continue;
      visited.add(key);
      previous.set(key, { from: source, patch });
      if (compareVersions(next, target) === 0) {
        const chain = [];
        let cursor = key;
        while (previous.has(cursor)) {
          const step = previous.get(cursor);
          const stepTo = updatePatchTargetVersion(step.patch, target);
          chain.unshift({
            from: versionLabel(step.from),
            to: versionLabel(stepTo),
            fileName: String(step.patch.fileName || ""),
          });
          cursor = String(step.from).toLowerCase();
        }
        const first = chain[0];
        if (!first) return null;
        const firstRecord = previous.get(String(first.to).replace(/^v/i, "").toLowerCase());
        return {
          patch: firstRecord?.patch || patch,
          chain,
        };
      }
      queue.push(next);
    }
  }
  return null;
}

function selectUpdatePackage(raw, latest) {
  const packages = raw.packages && typeof raw.packages === "object" ? raw.packages : {};
  const patchList = [
    ...(Array.isArray(raw.patches) ? raw.patches : []),
    ...(Array.isArray(packages.patches) ? packages.patches : []),
  ];
  const patch = patchList
    .filter(item => patchMatchesCurrentVersion(item, latest) && updatePackageUrl(item) && updatePackageMatchesRuntimeConditions(item))
    .sort(sortUpdatePackagesByPreference)[0];
  if (patch) {
    return normalizeUpdatePackage(patch, {
      kind: "patch",
      label: "更新包",
      toVersion: latest,
    });
  }
  const chained = findChainedUpdatePatch(patchList, latest);
  if (chained?.patch) {
    return normalizeUpdatePackage(chained.patch, {
      kind: "patch",
      label: "Update patch",
      toVersion: updatePatchTargetVersion(chained.patch, latest),
      chain: chained.chain,
      chainStep: 1,
      chainTotal: chained.chain.length,
      finalVersion: latest,
    });
  }
  const fullSource = packages.full || raw.fullPackage || raw.full_package || raw.installer || raw;
  return normalizeUpdatePackage(fullSource, {
    kind: "full",
    label: "完整安装包",
    toVersion: latest,
  });
}

function selectSameVersionRepairPackage(raw, latest) {
  const packages = raw.packages && typeof raw.packages === "object" ? raw.packages : {};
  const patchList = [
    ...(Array.isArray(raw.patches) ? raw.patches : []),
    ...(Array.isArray(packages.patches) ? packages.patches : []),
  ];
  const patch = findSameVersionRepairPatch(patchList, latest);
  if (!patch) return normalizeUpdatePackage({}, { kind: "", label: "" });
  return normalizeUpdatePackage(patch, {
    kind: "patch",
    label: "Official repair patch",
    toVersion: latest,
    repairUpdate: true,
  });
}

function updateInfoPayload(settings, result = null) {
  if (!UPDATE_FEATURE_ENABLED) {
    return {
      ok: true,
      currentVersion: versionLabel(APP_VERSION),
      appVersion: APP_VERSION,
      status: "disabled",
      latestVersion: "",
      updateAvailable: false,
      forceRequired: false,
      urgentUpdate: false,
      forcePrompt: false,
      minRequiredVersion: "",
      updateSize: "",
      releaseTime: "",
      downloadUrl: "",
      packageKind: "",
      packageLabel: "",
      packageProfile: "",
      packageFromVersion: "",
      packageToVersion: "",
      packageSha256: "",
      packageSizeBytes: 0,
    requiresMissingSubtitleRuntime: false,
    requiresMissingSpeakerDiarizationRuntime: false,
    requiresRuntimeIntegrityRepair: false,
      repairUpdate: false,
      sameVersionRepair: false,
      updateChain: [],
      updateChainStep: 0,
      updateChainTotal: 0,
      updateFinalVersion: "",
      backgroundDownloadStatus: "",
      backgroundPackagePath: "",
      backgroundDownloadedAt: "",
      backgroundSha256Verified: false,
      backgroundSha256: "",
      backgroundError: "",
      manifestNotModified: false,
      checkError: "",
      notes: [],
      error: "",
      updateChecksDisabled: true,
      updateInstallDisabled: true,
      updateInstallDisabledReason: "checks_disabled",
      updateInstallDisabledMessage: "当前入口不能检查在线更新。",
      updateDisabledReason: app.isPackaged ? "runtime_incomplete" : "source_tree",
      updateDisabledMessage: app.isPackaged
        ? "当前运行目录不是完整客户端，无法安全应用在线更新。请完整解压官方客户端后，从其中的主程序启动。"
        : "当前运行的是述影源码目录。源码不参与客户在线更新，请从完整解压的述影客户端启动。",
      ...publicUpdateSettings({
        ...settings,
        endpoint: "",
        autoCheck: false,
        startupNotify: false,
        forceUpdate: false,
        backgroundDownload: false,
      }),
    };
  }
  const lastResult = reconcileUpdateResultForCurrentVersion(result || settings.lastResult || null);
  const urgentUpdate = Boolean(
    lastResult?.updateAvailable
    && lastResult?.downloadUrl
    && (lastResult?.urgentUpdate || lastResult?.forcePrompt)
  );
  return {
    ok: true,
    currentVersion: versionLabel(APP_VERSION),
    appVersion: APP_VERSION,
    status: lastResult?.status || (settings.endpoint ? "idle" : "not_configured"),
    latestVersion: lastResult?.latestVersion || "",
    updateAvailable: Boolean(lastResult?.updateAvailable),
    // Server-side force/minimum-version flags are retained only for backward
    // compatibility with old manifests; they never block this client.
    forceRequired: false,
    urgentUpdate,
    forcePrompt: urgentUpdate,
    minRequiredVersion: "",
    updateSize: lastResult?.updateSize || "",
    releaseTime: lastResult?.releaseTime || "",
    downloadUrl: lastResult?.downloadUrl || "",
    packageKind: lastResult?.packageKind || "",
    packageLabel: lastResult?.packageLabel || "",
    packageProfile: lastResult?.packageProfile || "",
    packageFromVersion: lastResult?.packageFromVersion || "",
    packageToVersion: lastResult?.packageToVersion || "",
    packageSha256: lastResult?.packageSha256 || "",
    packageSizeBytes: Number(lastResult?.packageSizeBytes || 0),
    requiresMissingSubtitleRuntime: Boolean(lastResult?.requiresMissingSubtitleRuntime),
    requiresMissingSpeakerDiarizationRuntime: Boolean(lastResult?.requiresMissingSpeakerDiarizationRuntime),
    requiresRuntimeIntegrityRepair: Boolean(lastResult?.requiresRuntimeIntegrityRepair),
    repairUpdate: Boolean(lastResult?.repairUpdate),
    sameVersionRepair: Boolean(lastResult?.sameVersionRepair),
    updateChain: Array.isArray(lastResult?.updateChain) ? lastResult.updateChain : [],
    updateChainStep: Number(lastResult?.updateChainStep || 0),
    updateChainTotal: Number(lastResult?.updateChainTotal || 0),
    updateFinalVersion: lastResult?.updateFinalVersion || "",
    backgroundDownloadStatus: lastResult?.backgroundDownloadStatus || "",
    backgroundPackagePath: lastResult?.backgroundPackagePath || "",
    backgroundDownloadedAt: lastResult?.backgroundDownloadedAt || "",
    backgroundSha256Verified: Boolean(lastResult?.backgroundSha256Verified),
    backgroundSha256: lastResult?.backgroundSha256 || "",
    backgroundError: lastResult?.backgroundError || "",
    manifestNotModified: Boolean(lastResult?.manifestNotModified),
    checkError: lastResult?.checkError || "",
    notes: Array.isArray(lastResult?.notes) ? lastResult.notes : [],
    error: lastResult?.error || "",
    updateChecksDisabled: false,
    updateInstallDisabled: !UPDATE_INSTALL_ENABLED,
    updateInstallDisabledReason: UPDATE_INSTALL_ENABLED ? "" : "source_tree",
    updateInstallDisabledMessage: UPDATE_INSTALL_ENABLED ? "" : UPDATE_INSTALL_DISABLED_MESSAGE,
    updateDisabledReason: "",
    updateDisabledMessage: "",
    ...publicUpdateSettings(settings),
  };
}

async function readUpdateManifestSource(endpoint, options = {}) {
  const source = String(endpoint || "").trim();
  if (!source) throw new Error("请先填写版本检测地址。");
  if (/^file:/i.test(source)) {
    const manifestPath = fileURLToPath(source);
    const manifest = JSON.parse(await fs.promises.readFile(manifestPath, "utf8"));
    return {
      manifest: { ...manifest, __sourceDir: path.dirname(manifestPath) },
      etag: "",
      notModified: false,
    };
  }
  if (path.isAbsolute(source)) {
    const manifest = JSON.parse(await fs.promises.readFile(source, "utf8"));
    return {
      manifest: { ...manifest, __sourceDir: path.dirname(source) },
      etag: "",
      notModified: false,
    };
  }
  if (!/^https?:\/\//i.test(source)) {
    throw new Error("版本检测地址需要是 https://、http://、file:// 或本机绝对路径。");
  }
  if (typeof fetch !== "function") {
    throw new Error("当前 Electron 运行时不支持 fetch，无法读取远程 latest.json。");
  }
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 12000);
  try {
    const headers = { "accept": "application/json" };
    const etag = String(options.etag || "").trim();
    if (etag) headers["if-none-match"] = etag;
    const response = await fetch(source, {
      cache: "no-cache",
      signal: controller.signal,
      headers,
    });
    if (response.status === 304) {
      return { manifest: null, etag, notModified: true };
    }
    if (!response.ok) throw new Error(`版本服务器返回 ${response.status}`);
    return {
      manifest: await response.json(),
      etag: String(response.headers.get("etag") || "").trim(),
      notModified: false,
    };
  } finally {
    clearTimeout(timer);
  }
}

function normalizeUpdateManifest(manifest, settings) {
  const raw = manifest && typeof manifest === "object" ? manifest : {};
  const latest = String(raw.version || raw.latestVersion || raw.latest_version || "").trim();
  const releaseTime = String(raw.releaseTime || raw.release_time || raw.pubDate || raw.publishedAt || raw.published_at || "").trim();
  const notesSource = raw.notes ?? raw.releaseNotes ?? raw.release_notes ?? raw.changelog ?? "";
  const notes = Array.isArray(notesSource)
    ? notesSource.map(item => String(item)).filter(Boolean).slice(0, 8)
    : String(notesSource || "")
      .split(/\r?\n/)
      .map(line => line.trim())
      .filter(Boolean)
      .slice(0, 8);
  if (!latest) throw new Error("latest.json 缺少 version 字段。");
  const updateAvailable = compareVersions(latest, APP_VERSION) > 0;
  const selectedPackage = updateAvailable
    ? selectUpdatePackage(raw, latest)
    : selectSameVersionRepairPackage(raw, latest);
  const repairUpdate = Boolean(!updateAvailable && selectedPackage.repairUpdate && selectedPackage.downloadUrl);
  // A newer manifest version alone is not enough to lock the client. Every
  // supported source version must resolve to a real direct patch, a verified
  // patch chain, or the full fallback package. Without that URL, older
  // clients were force-locked on "waiting for background download" even
  // though there was nothing they could download.
  const packageAvailable = Boolean(selectedPackage.downloadUrl) && (updateAvailable || repairUpdate);
  const urgentUpdate = Boolean(packageAvailable && updateManifestUrgentPromptEnabled(raw, selectedPackage));
  const packageUnavailableError = updateAvailable && !selectedPackage.downloadUrl
    ? `官方更新清单没有为当前版本 ${versionLabel(APP_VERSION)} 提供下一跳更新包。请补齐从当前版本连续升级到最新版的增量补丁链，或提供完整安装包。`
    : "";
  if (selectedPackage.downloadUrl && raw.__sourceDir && isRelativeUpdatePackageTarget(selectedPackage.downloadUrl)) {
    selectedPackage.downloadUrl = path.resolve(raw.__sourceDir, selectedPackage.downloadUrl);
  }
  return {
    status: packageUnavailableError ? "error" : (packageAvailable ? "available" : "latest"),
    latestVersion: versionLabel(latest),
    updateAvailable: packageAvailable,
    forceRequired: false,
    urgentUpdate,
    forcePrompt: urgentUpdate,
    repairUpdate,
    sameVersionRepair: repairUpdate,
    minRequiredVersion: "",
    updateSize: selectedPackage.updateSize,
    releaseTime,
    downloadUrl: selectedPackage.downloadUrl,
    packageKind: selectedPackage.packageKind,
    packageLabel: selectedPackage.packageLabel,
    packageProfile: selectedPackage.packageProfile,
    packageFromVersion: selectedPackage.fromVersion,
    packageToVersion: selectedPackage.toVersion,
    packageSha256: selectedPackage.sha256,
    packageSizeBytes: selectedPackage.sizeBytes,
    requiresMissingSubtitleRuntime: Boolean(selectedPackage.requiresMissingSubtitleRuntime),
    requiresMissingSpeakerDiarizationRuntime: Boolean(selectedPackage.requiresMissingSpeakerDiarizationRuntime),
    requiresRuntimeIntegrityRepair: Boolean(selectedPackage.requiresRuntimeIntegrityRepair),
    updateChain: selectedPackage.updateChain,
    updateChainStep: selectedPackage.updateChainStep,
    updateChainTotal: selectedPackage.updateChainTotal,
    updateFinalVersion: selectedPackage.updateFinalVersion,
    notes,
    checkedAt: new Date().toISOString(),
    checkedAppVersion: APP_VERSION,
    error: packageUnavailableError,
  };
}

function updateResultPackageKey(result = {}) {
  const downloadUrl = String(result.downloadUrl || "").trim();
  if (!downloadUrl) return "";
  return [
    downloadUrl,
    String(result.packageKind || "").trim().toLowerCase(),
    String(result.packageToVersion || result.latestVersion || "").trim().toLowerCase(),
    normalizeSha256(result.packageSha256 || result.sha256 || ""),
    String(Number(result.packageSizeBytes || 0) || ""),
  ].join("|");
}

function updateResultsDescribeSamePackage(left = {}, right = {}) {
  const leftKey = updateResultPackageKey(left);
  const rightKey = updateResultPackageKey(right);
  return Boolean(leftKey && rightKey && leftKey === rightKey);
}

function updatePackageMetaFromResult(result = {}) {
  return {
    packageKind: String(result.packageKind || ""),
    packageLabel: String(result.packageLabel || ""),
    packageProfile: String(result.packageProfile || ""),
    latestVersion: String(result.latestVersion || ""),
    packageToVersion: String(result.packageToVersion || ""),
    packageSizeBytes: Number(result.packageSizeBytes || 0),
    sha256: String(result.packageSha256 || result.sha256 || ""),
    repairUpdate: Boolean(result.repairUpdate || result.sameVersionRepair),
    sameVersionRepair: Boolean(result.sameVersionRepair),
    requiresMissingSubtitleRuntime: Boolean(result.requiresMissingSubtitleRuntime),
    requiresMissingSpeakerDiarizationRuntime: Boolean(result.requiresMissingSpeakerDiarizationRuntime),
    requiresRuntimeIntegrityRepair: Boolean(result.requiresRuntimeIntegrityRepair),
    updateChain: Array.isArray(result.updateChain) ? result.updateChain : [],
    updateChainStep: Number(result.updateChainStep || 0),
    updateChainTotal: Number(result.updateChainTotal || 0),
    updateFinalVersion: String(result.updateFinalVersion || ""),
  };
}

async function preservePreparedUpdatePackage(nextResult = {}, previousResult = {}) {
  previousResult = sanitizeManagedUpdatePackageState(previousResult) || {};
  const previousPath = String(previousResult?.backgroundPackagePath || "").trim();
  if (!previousPath || previousResult?.backgroundDownloadStatus !== "ready") return nextResult;
  if (!updateResultsDescribeSamePackage(previousResult, nextResult)) return nextResult;

  let candidate = "";
  try {
    candidate = localUpdatePackagePath(previousPath);
    const stat = await fs.promises.stat(candidate);
    const meta = updatePackageMetaFromResult(nextResult);
    if (!stat.isFile() || !cachedUpdatePackageMatchesRequest(candidate, stat, nextResult.downloadUrl, meta, { allowAnyFileName: true })) {
      return nextResult;
    }
    const verification = await verifyUpdatePackage(candidate, nextResult.packageSha256 || "");
    return {
      ...nextResult,
      backgroundDownloadStatus: "ready",
      backgroundPackagePath: candidate,
      backgroundDownloadedAt: previousResult.backgroundDownloadedAt || new Date().toISOString(),
      backgroundSha256Verified: verification.verified,
      backgroundSha256: verification.sha256 || previousResult.backgroundSha256 || "",
      backgroundError: "",
    };
  } catch (_error) {
    removeCachedUpdatePackage(candidate);
    return nextResult;
  }
}

async function checkForUpdates(input = {}) {
  if (!UPDATE_FEATURE_ENABLED) return updateInfoPayload(readUpdateSettings());
  if (activeUpdateCheckPromise) return activeUpdateCheckPromise;
  activeUpdateCheckPromise = (async () => {
    const settings = readUpdateSettings();
    const requested = input.settings && typeof input.settings === "object" ? input.settings : input;
    const requestedEndpoint = ALLOW_LOCAL_UPDATE_ENDPOINT ? requested.endpoint : "";
    const endpoint = sanitizeUpdateEndpoint(requestedEndpoint || settings.endpoint || "");
    const nextSettings = {
      ...settings,
      ...publicUpdateSettings({ ...settings, ...(requested || {}) }),
      endpoint,
    };
    const checkedAt = new Date().toISOString();
    const canRevalidateCachedManifest = Boolean(
      settings.lastResult
      && String(settings.lastResult.checkedAppVersion || "") === APP_VERSION
      && String(settings.manifestEndpoint || "") === endpoint
      && String(settings.manifestEtag || "").trim(),
    );
  try {
    const manifestResponse = await readUpdateManifestSource(endpoint, {
      etag: canRevalidateCachedManifest ? settings.manifestEtag : "",
    });
    if (manifestResponse.notModified && settings.lastResult) {
      const result = reconcileUpdateResultForCurrentVersion({
        ...settings.lastResult,
        checkedAt,
        manifestNotModified: true,
        checkError: "",
        error: "",
      });
      const saved = writeUpdateSettings({
        ...nextSettings,
        lastChecked: checkedAt,
        manifestEtag: manifestResponse.etag || settings.manifestEtag || "",
        manifestEndpoint: endpoint,
        lastResult: result,
      });
      return updateInfoPayload(saved, result);
    }
    const normalizedResult = {
      ...normalizeUpdateManifest(manifestResponse.manifest, nextSettings),
      manifestNotModified: false,
    };
    const result = await preservePreparedUpdatePackage(normalizedResult, settings.lastResult || {});
    const saved = writeUpdateSettings({
      ...nextSettings,
      lastChecked: checkedAt,
      manifestEtag: manifestResponse.etag || "",
      manifestEndpoint: endpoint,
      lastResult: result,
    });
    return updateInfoPayload(saved, result);
  } catch (error) {
    const errorText = String(error && error.message ? error.message : error);
    const reconciledCachedResult = reconcileUpdateResultForCurrentVersion(settings.lastResult);
    const cachedEndpointMatches = Boolean(
      String(settings.manifestEndpoint || "").trim()
      && String(settings.manifestEndpoint || "").trim() === endpoint,
    );
    const cachedAppVersionMatches = Boolean(
      reconciledCachedResult
      && String(reconciledCachedResult.checkedAppVersion || "").trim() === APP_VERSION,
    );
    const cachedAvailableResult = (
      reconciledCachedResult?.updateAvailable
      && cachedEndpointMatches
      && cachedAppVersionMatches
      && !isLegacySmokeUpdateResult(reconciledCachedResult)
    ) ? reconciledCachedResult : null;
    const result = cachedAvailableResult
      ? {
        ...cachedAvailableResult,
        checkedAt,
        checkError: errorText,
        error: "",
      }
      : {
        status: endpoint ? "error" : "not_configured",
        latestVersion: "",
        updateAvailable: false,
        forceRequired: false,
        urgentUpdate: false,
        forcePrompt: false,
        minRequiredVersion: "",
        updateSize: "",
        releaseTime: "",
        downloadUrl: "",
        notes: [],
        checkedAt,
        checkError: errorText,
        error: errorText,
      };
    const saved = writeUpdateSettings({
      ...nextSettings,
      lastChecked: checkedAt,
      manifestEtag: cachedAvailableResult ? settings.manifestEtag : "",
      manifestEndpoint: cachedAvailableResult ? settings.manifestEndpoint : "",
      lastResult: result,
    });
    return updateInfoPayload(saved, result);
  }
  })();
  try {
    return await activeUpdateCheckPromise;
  } finally {
    activeUpdateCheckPromise = null;
  }
}

function normalizeSha256(value = "") {
  return String(value || "").trim().toLowerCase().replace(/^sha256[:=]/i, "").replace(/\s+/g, "");
}

function safeUpdateFileName(value = "") {
  const cleaned = String(value || "")
    .trim()
    .replace(/[<>:"/\\|?*\x00-\x1F]/g, "-")
    .replace(/\.+$/g, "")
    .slice(0, 180);
  return cleaned || "shuying-update-package.bin";
}

function contentDispositionFileName(value = "") {
  const header = String(value || "");
  const utf8Match = header.match(/filename\*=UTF-8''([^;]+)/i);
  if (utf8Match) {
    try {
      return decodeURIComponent(utf8Match[1].trim().replace(/^"|"$/g, ""));
    } catch (_error) {
      return utf8Match[1].trim().replace(/^"|"$/g, "");
    }
  }
  const plainMatch = header.match(/filename="?([^";]+)"?/i);
  return plainMatch ? plainMatch[1].trim() : "";
}

function updateFileNameFromUrl(target, meta = {}) {
  try {
    const url = new URL(target);
    const fromPath = path.posix.basename(url.pathname || "");
    if (fromPath) return safeUpdateFileName(decodeURIComponent(fromPath));
  } catch (_error) {
    const fromPath = path.basename(String(target || ""));
    if (fromPath) return safeUpdateFileName(fromPath);
  }
  const version = safeUpdateFileName(String(meta.latestVersion || meta.packageToVersion || APP_VERSION).replace(/^v/i, ""));
  const kind = safeUpdateFileName(String(meta.packageKind || "update"));
  return `shuying-ai-pc-${version}-${kind}.bin`;
}

function sha256File(filePath) {
  return new Promise((resolve, reject) => {
    const hash = crypto.createHash("sha256");
    const stream = fs.createReadStream(filePath);
    stream.on("data", chunk => hash.update(chunk));
    stream.on("error", reject);
    stream.on("end", () => resolve(hash.digest("hex")));
  });
}

async function verifyUpdatePackage(filePath, expectedSha256 = "") {
  const expected = normalizeSha256(expectedSha256);
  if (!expected) return { verified: false, sha256: "" };
  const actual = normalizeSha256(await sha256File(filePath));
  if (actual !== expected) {
    throw new Error(`更新包 SHA256 校验失败，已阻止打开。服务器：${expected}，本机：${actual}`);
  }
  return { verified: true, sha256: actual };
}

function localUpdatePackagePath(target) {
  if (/^file:/i.test(target)) return fileURLToPath(target);
  if (path.isAbsolute(target)) return target;
  return path.resolve(target);
}

function isRelativeUpdatePackageTarget(target = "") {
  const value = String(target || "").trim();
  return Boolean(value && !/^https?:\/\//i.test(value) && !/^file:/i.test(value) && !path.isAbsolute(value));
}

function isPathInsideDir(parentDir, candidatePath) {
  const parent = path.resolve(parentDir);
  const candidate = path.resolve(candidatePath);
  const relative = path.relative(parent, candidate);
  return Boolean(relative) && !relative.startsWith("..") && !path.isAbsolute(relative);
}

function removeCachedUpdatePackage(filePath) {
  if (!filePath) return;
  const packageDir = updateDownloadDir();
  if (!isPathInsideDir(packageDir, filePath)) return;
  fs.rmSync(filePath, { force: true });
}

function finiteProgressNumber(value, fallback = 0) {
  const number = Number(value);
  return Number.isFinite(number) ? number : fallback;
}

function updateDownloadPercent(receivedBytes = 0, totalBytes = 0, fallback = 0) {
  const received = Math.max(0, finiteProgressNumber(receivedBytes, 0));
  const total = Math.max(0, finiteProgressNumber(totalBytes, 0));
  if (total > 0) return Math.max(0, Math.min(100, received / total * 100));
  return Math.max(0, Math.min(100, finiteProgressNumber(fallback, 0)));
}

function updateDownloadProgressBase(input = {}, meta = {}) {
  return {
    mode: String(input.progressMode || "foreground"),
    packageKind: String(meta.packageKind || input.packageKind || ""),
    packageLabel: String(meta.packageLabel || input.packageLabel || ""),
    latestVersion: String(meta.latestVersion || input.latestVersion || ""),
    packageToVersion: String(meta.packageToVersion || input.packageToVersion || ""),
    totalBytes: Math.max(0, finiteProgressNumber(meta.packageSizeBytes || input.packageSizeBytes, 0)),
  };
}

function emitUpdateDownloadProgress(payload = {}, options = {}) {
  const now = Date.now();
  const status = String(payload.status || "downloading");
  const force = Boolean(options.force || status !== "downloading");
  if (!force && now - lastUpdateDownloadProgressEmitAt < 180) return;
  lastUpdateDownloadProgressEmitAt = now;

  const receivedBytes = Math.max(0, finiteProgressNumber(payload.receivedBytes, 0));
  const totalBytes = Math.max(0, finiteProgressNumber(payload.totalBytes, 0));
  const terminal = ["ready", "done", "cached", "error"].includes(status);
  const fallbackPercent = terminal && status !== "error" ? 100 : finiteProgressNumber(payload.percent, 0);
  const percent = updateDownloadPercent(receivedBytes, totalBytes, fallbackPercent);
  const bytesPerSecond = Math.max(0, finiteProgressNumber(payload.bytesPerSecond, 0));
  const etaSeconds = bytesPerSecond > 0 && totalBytes > receivedBytes
    ? Math.ceil((totalBytes - receivedBytes) / bytesPerSecond)
    : Math.max(0, finiteProgressNumber(payload.etaSeconds, 0));
  const normalized = {
    mode: String(payload.mode || "foreground"),
    status,
    phase: String(payload.phase || status),
    message: String(payload.message || ""),
    packageKind: String(payload.packageKind || ""),
    packageLabel: String(payload.packageLabel || ""),
    latestVersion: String(payload.latestVersion || ""),
    packageToVersion: String(payload.packageToVersion || ""),
    packagePath: String(payload.packagePath || ""),
    receivedBytes,
    totalBytes,
    percent,
    bytesPerSecond,
    etaSeconds,
    at: new Date().toISOString(),
  };

  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send(UPDATE_DOWNLOAD_PROGRESS_CHANNEL, normalized);
    try {
      if (status === "downloading" || status === "connecting" || status === "verifying") {
        mainWindow.setProgressBar(Math.max(0.02, Math.min(1, percent / 100 || 0.02)));
      } else if (terminal) {
        mainWindow.setProgressBar(-1);
      }
    } catch (_error) {
      // Progress in the renderer is the source of truth; taskbar progress is best effort.
    }
  }
}

function cachedUpdatePackageMatchesRequest(candidate, stat, target, meta = {}, options = {}) {
  if (!options.allowAnyFileName && /^https?:\/\//i.test(target)) {
    const expectedName = updateFileNameFromUrl(target, meta);
    if (expectedName && path.basename(candidate) !== expectedName) return false;
  }
  const expectedBytes = Number(meta.packageSizeBytes || 0);
  if (Number.isFinite(expectedBytes) && expectedBytes > 0 && stat.size !== expectedBytes) return false;
  return true;
}

function updateDownloadRequestKey(target, meta = {}) {
  return [
    String(target || "").trim(),
    String(updateFileNameFromUrl(target, meta) || "").trim().toLowerCase(),
    String(meta.packageKind || "").trim().toLowerCase(),
    String(meta.packageToVersion || meta.latestVersion || "").trim().toLowerCase(),
    normalizeSha256(meta.sha256 || meta.packageSha256 || ""),
    String(Number(meta.packageSizeBytes || 0) || ""),
  ].join("|");
}

async function findCachedUpdatePackage(target, meta = {}) {
  if (!/^https?:\/\//i.test(target)) return null;
  const candidate = path.join(updateDownloadDir(), updateFileNameFromUrl(target, meta));
  try {
    const stat = await fs.promises.stat(candidate);
    if (!stat.isFile() || !cachedUpdatePackageMatchesRequest(candidate, stat, target, meta)) return null;
    return { packagePath: candidate, stat };
  } catch (_error) {
    return null;
  }
}

async function runSingleUpdatePackageDownload(target, meta = {}, options = {}) {
  const key = updateDownloadRequestKey(target, meta);
  const active = activeUpdatePackageDownloads.get(key);
  if (active) {
    return { packagePath: await active, reusedActiveDownload: true };
  }
  const promise = downloadRemoteUpdatePackage(target, meta, options);
  activeUpdatePackageDownloads.set(key, promise);
  try {
    return { packagePath: await promise, reusedActiveDownload: false };
  } finally {
    if (activeUpdatePackageDownloads.get(key) === promise) {
      activeUpdatePackageDownloads.delete(key);
    }
  }
}

async function downloadRemoteUpdatePackage(target, meta = {}, options = {}) {
  if (typeof fetch !== "function") {
    throw new Error("当前 Electron 运行时不支持 fetch，无法下载远程更新包。");
  }
  const progressBase = {
    ...updateDownloadProgressBase(options.progressInput || {}, meta),
    ...(options.progressBase || {}),
  };
  emitUpdateDownloadProgress({
    ...progressBase,
    status: "connecting",
    phase: "connecting",
    message: "正在连接官方更新包",
  }, { force: true });
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 10 * 60 * 1000);
  let response = null;
  try {
    response = await fetch(target, {
      cache: "no-store",
      signal: controller.signal,
      headers: { "accept": "application/octet-stream,*/*" },
    });
  } finally {
    clearTimeout(timer);
  }
  if (!response || !response.ok) {
    throw new Error(`更新包下载失败：服务器返回 ${response ? response.status : "无响应"}`);
  }

  const name = safeUpdateFileName(contentDispositionFileName(response.headers.get("content-disposition")) || updateFileNameFromUrl(target, meta));
  const targetPath = path.join(updateDownloadDir(), name);
  const tempPath = `${targetPath}.download`;
  fs.rmSync(tempPath, { force: true });

  const expectedBytes = Number(response.headers.get("content-length") || meta.packageSizeBytes || 0);
  const downloadProgressBase = {
    ...progressBase,
    totalBytes: Math.max(0, finiteProgressNumber(expectedBytes, 0)),
  };
  const startedAt = Date.now();
  let receivedBytes = 0;
  const emitChunkProgress = (extra = {}, force = false) => {
    const elapsedSeconds = Math.max(0.001, (Date.now() - startedAt) / 1000);
    const bytesPerSecond = receivedBytes / elapsedSeconds;
    emitUpdateDownloadProgress({
      ...downloadProgressBase,
      status: "downloading",
      phase: "downloading",
      receivedBytes,
      bytesPerSecond,
      ...extra,
    }, { force });
  };
  emitChunkProgress({ message: "正在下载更新包" }, true);

  if (response.body && typeof Readable.fromWeb === "function") {
    const progressStream = new Transform({
      transform(chunk, _encoding, callback) {
        receivedBytes += chunk.length;
        emitChunkProgress();
        callback(null, chunk);
      },
    });
    await pipeline(Readable.fromWeb(response.body), progressStream, fs.createWriteStream(tempPath));
  } else {
    const buffer = Buffer.from(await response.arrayBuffer());
    receivedBytes = buffer.byteLength;
    emitChunkProgress({ message: "更新包已接收" }, true);
    await fs.promises.writeFile(tempPath, buffer);
  }

  const stat = await fs.promises.stat(tempPath);
  if (Number.isFinite(expectedBytes) && expectedBytes > 0 && stat.size !== expectedBytes) {
    fs.rmSync(tempPath, { force: true });
    throw new Error(`更新包下载不完整：应为 ${expectedBytes} 字节，实际 ${stat.size} 字节。`);
  }
  fs.rmSync(targetPath, { force: true });
  await fs.promises.rename(tempPath, targetPath);
  emitUpdateDownloadProgress({
    ...downloadProgressBase,
    status: "done",
    phase: "downloaded",
    message: "更新包下载完成",
    receivedBytes: stat.size,
    totalBytes: stat.size || downloadProgressBase.totalBytes,
    percent: 100,
  }, { force: true });
  return targetPath;
}

async function prepareUpdatePackage(input = {}) {
  const settings = readUpdateSettings();
  const lastResult = settings.lastResult || {};
  const target = String(input.downloadUrl || lastResult.downloadUrl || "").trim();
  const requestedCachedTarget = String(input.packagePath || input.backgroundPackagePath || lastResult.backgroundPackagePath || "").trim();
  const isRemote = /^https?:\/\//i.test(target);
  const cachedTarget = requestedCachedTarget && (!isRemote || isManagedUpdatePackagePath(requestedCachedTarget))
    ? requestedCachedTarget
    : "";
  if (!target && !cachedTarget) throw new Error("latest.json 里还没有下载地址，无法准备更新包。");

  const meta = {
    packageKind: String(input.packageKind || lastResult.packageKind || ""),
    packageLabel: String(input.packageLabel || lastResult.packageLabel || ""),
    latestVersion: String(input.latestVersion || lastResult.latestVersion || ""),
    packageToVersion: String(input.packageToVersion || lastResult.packageToVersion || ""),
    packageSizeBytes: Number(input.packageSizeBytes || lastResult.packageSizeBytes || 0),
    sha256: String(input.sha256 || input.packageSha256 || lastResult.packageSha256 || ""),
    repairUpdate: Boolean(input.repairUpdate || input.sameVersionRepair || lastResult.repairUpdate || lastResult.sameVersionRepair),
    sameVersionRepair: Boolean(input.sameVersionRepair || lastResult.sameVersionRepair),
    updateChain: Array.isArray(input.updateChain) ? input.updateChain : Array.isArray(lastResult.updateChain) ? lastResult.updateChain : [],
    updateChainStep: Number(input.updateChainStep || lastResult.updateChainStep || 0),
    updateChainTotal: Number(input.updateChainTotal || lastResult.updateChainTotal || 0),
    updateFinalVersion: String(input.updateFinalVersion || lastResult.updateFinalVersion || ""),
  };
  const targetVersion = String(meta.packageToVersion || meta.latestVersion || "").trim();
  if (targetVersion && compareVersions(targetVersion, APP_VERSION) < 0) {
    throw new Error(`Refusing same-version or downgrade update: ${versionLabel(targetVersion)} <= ${versionLabel(APP_VERSION)}`);
  }
  if (targetVersion && compareVersions(targetVersion, APP_VERSION) === 0 && !meta.repairUpdate) {
    throw new Error(`Refusing same-version update without official repair marker: ${versionLabel(targetVersion)}`);
  }
  const progressInput = { ...input, progressMode: input.progressMode || "foreground" };
  const progressBase = updateDownloadProgressBase(progressInput, meta);
  try {
    const expectedSha256 = meta.sha256;
    let packagePath = "";
    let cached = false;
    if (cachedTarget) {
      const candidate = localUpdatePackagePath(cachedTarget);
      try {
        const cachedStat = await fs.promises.stat(candidate);
        if (cachedStat.isFile() && cachedUpdatePackageMatchesRequest(candidate, cachedStat, target, meta, { allowAnyFileName: true })) {
          packagePath = candidate;
          cached = true;
          emitUpdateDownloadProgress({
            ...progressBase,
            status: "cached",
            phase: "cached",
            packagePath,
            message: "已找到本机更新包",
            receivedBytes: cachedStat.size,
            totalBytes: cachedStat.size || progressBase.totalBytes,
            percent: 100,
          }, { force: true });
        } else if (cachedStat.isFile()) {
          removeCachedUpdatePackage(candidate);
        }
      } catch (_error) {
        packagePath = "";
      }
    }
    if (!packagePath && isRemote) {
      const cachedPackage = await findCachedUpdatePackage(target, meta);
      if (cachedPackage) {
        packagePath = cachedPackage.packagePath;
        cached = true;
        emitUpdateDownloadProgress({
          ...progressBase,
          status: "cached",
          phase: "cached",
          packagePath,
          message: "已找到本机更新包",
          receivedBytes: cachedPackage.stat.size,
          totalBytes: cachedPackage.stat.size || progressBase.totalBytes,
          percent: 100,
        }, { force: true });
      }
    }
    if (!packagePath) {
      if (isRemote) {
        const download = await runSingleUpdatePackageDownload(target, meta, { progressInput, progressBase });
        packagePath = download.packagePath;
        cached = Boolean(download.reusedActiveDownload);
      } else {
        packagePath = localUpdatePackagePath(target);
      }
    }

    let stat = await fs.promises.stat(packagePath);
    if (!stat.isFile()) throw new Error("更新包路径不是文件，无法打开。");
    emitUpdateDownloadProgress({
      ...progressBase,
      status: "verifying",
      phase: "verifying",
      message: "正在校验更新包完整性",
      receivedBytes: stat.size,
      totalBytes: stat.size || progressBase.totalBytes,
      percent: 100,
    }, { force: true });
    let verification;
    try {
      verification = await verifyUpdatePackage(packagePath, expectedSha256);
    } catch (error) {
      if (!cached || !isRemote) throw error;
      removeCachedUpdatePackage(packagePath);
      const download = await runSingleUpdatePackageDownload(target, meta, { progressInput, progressBase });
      packagePath = download.packagePath;
      cached = false;
      stat = await fs.promises.stat(packagePath);
      if (!stat.isFile()) throw error;
      emitUpdateDownloadProgress({
        ...progressBase,
        status: "verifying",
        phase: "verifying",
        message: "正在校验新下载的更新包",
        receivedBytes: stat.size,
        totalBytes: stat.size || progressBase.totalBytes,
        percent: 100,
      }, { force: true });
      verification = await verifyUpdatePackage(packagePath, expectedSha256);
    }
    emitUpdateDownloadProgress({
      ...progressBase,
      status: "ready",
      phase: "ready",
      packagePath,
      message: "更新包已下载并校验完成",
      receivedBytes: stat.size,
      totalBytes: stat.size || progressBase.totalBytes,
      percent: 100,
    }, { force: true });
    return {
      ok: true,
      downloaded: !cached && isRemote,
      cached,
      packagePath,
      packageKind: meta.packageKind,
      packageLabel: meta.packageLabel,
      latestVersion: meta.latestVersion,
      packageToVersion: meta.packageToVersion,
      packageSizeBytes: meta.packageSizeBytes,
      packageSha256: expectedSha256,
      updateChain: meta.updateChain,
      updateChainStep: meta.updateChainStep,
      updateChainTotal: meta.updateChainTotal,
      updateFinalVersion: meta.updateFinalVersion,
      sha256Verified: verification.verified,
      sha256: verification.sha256,
    };
  } catch (error) {
    emitUpdateDownloadProgress({
      ...progressBase,
      status: "error",
      phase: "error",
      message: String(error && error.message ? error.message : error || "更新包下载失败").slice(0, 200),
    }, { force: true });
    throw error;
  }
}

function updatePatchLogPath() {
  return path.join(updateStorageDir("logs"), "patch-apply.log");
}

function updateRestartCandidatesPath() {
  return path.join(updateStorageDir("handoff"), `restart-candidates-${process.pid}-${Date.now()}.json`);
}

function updatePatchLauncherPath() {
  return path.join(updateStorageDir("handoff"), `apply-patch-${process.pid}-${Date.now()}.cmd`);
}

function updatePatchWatchdogPath() {
  return path.join(updateStorageDir("handoff"), `apply-patch-watchdog-${process.pid}-${Date.now()}.ps1`);
}

function updatePatchLauncherOutputPath() {
  return path.join(updateStorageDir("logs"), `patch-launcher-${process.pid}-${Date.now()}.log`);
}

function fileExists(filePath) {
  try {
    return Boolean(filePath && fs.statSync(filePath).isFile());
  } catch (_error) {
    return false;
  }
}

function directoryExists(dirPath) {
  try {
    return Boolean(dirPath && fs.statSync(dirPath).isDirectory());
  } catch (_error) {
    return false;
  }
}

function updateInstallRootDir() {
  const runtimeRoot = completePatchableRuntimeRoot() || bundledAppRuntimeRoot();
  if (runtimeRoot) return runtimeRoot;
  if (!app.isPackaged) return UPDATE_ROOT_DIR;
  const exeDir = process.execPath ? path.dirname(process.execPath) : "";
  const installCandidates = [
    exeDir,
    path.basename(ROOT_DIR).toLowerCase() === "resources" ? path.dirname(ROOT_DIR) : "",
    UPDATE_ROOT_DIR,
    path.join(PACKAGE_ROOT_DIR, "a"),
    PACKAGE_ROOT_DIR,
  ];
  // Customer ZIP packages may keep the runnable client below a stable
  // container directory (for example <install>\\SY or <install>\\a).
  const candidates = installCandidates.flatMap(candidate => candidate ? [
    candidate,
    path.join(candidate, "a"),
    path.join(candidate, "SY"),
  ] : []);
  const uniqueCandidates = [...new Set(candidates
    .filter(Boolean)
    .map(item => path.resolve(item)))];
  const completeRuntime = uniqueCandidates.find(candidate => (
    fileExists(path.join(candidate, "resources", "app.asar"))
  ));
  return completeRuntime || exeDir || UPDATE_ROOT_DIR || ROOT_DIR;
}

function runtimeExecutablePath(rootDir = updateInstallRootDir()) {
  const rootFull = path.resolve(String(rootDir || ""));
  const currentExe = process.execPath ? path.resolve(process.execPath) : "";
  if (currentExe && path.dirname(currentExe).toLowerCase() === rootFull.toLowerCase() && fileExists(currentExe)) {
    return currentExe;
  }
  try {
    const candidates = fs.readdirSync(rootFull, { withFileTypes: true })
      .filter(entry => entry.isFile() && /\.exe$/i.test(entry.name))
      .filter(entry => !/(setup|install|uninstall|update|patch)/i.test(entry.name))
      .map(entry => path.join(rootFull, entry.name));
    return candidates.find(fileExists) || "";
  } catch (_error) {
    return "";
  }
}

function updatePatchScriptPath() {
  const installRoot = updateInstallRootDir();
  const candidates = [
    path.join(ROOT_DIR, "update", "apply-update-patch.ps1"),
    path.join(installRoot, "resources", "update", "apply-update-patch.ps1"),
    path.join(installRoot, "update", "apply-update-patch.ps1"),
    path.join(ROOT_DIR, "scripts", "apply-update-patch.ps1"),
    path.join(installRoot, "scripts", "apply-update-patch.ps1"),
    path.join(APP_DIR, "scripts", "apply-update-patch.ps1"),
  ];
  const uniqueCandidates = [...new Set(candidates.map(item => path.resolve(item)))];
  return uniqueCandidates.find(fileExists) || uniqueCandidates[0];
}

function powershellExecutablePath() {
  const systemRoot = process.env.SystemRoot || "C:\\Windows";
  const systemPowerShell = path.join(systemRoot, "System32", "WindowsPowerShell", "v1.0", "powershell.exe");
  return fileExists(systemPowerShell) ? systemPowerShell : "powershell.exe";
}

function explorerExecutablePath() {
  const systemRoot = process.env.SystemRoot || "C:\\Windows";
  const explorerPath = path.join(systemRoot, "explorer.exe");
  return fileExists(explorerPath) ? explorerPath : "explorer.exe";
}

function addRestartCandidate(candidates, candidate = {}) {
  const filePath = path.resolve(String(candidate.path || ""));
  if (!fileExists(filePath)) return;
  const args = Array.isArray(candidate.args) ? candidate.args.map(item => String(item)) : [];
  const cwd = candidate.cwd ? path.resolve(String(candidate.cwd)) : ROOT_DIR;
  const key = `${filePath.toLowerCase()}|${args.join("\u0000")}`;
  if (candidates.some(item => item.key === key)) return;
  candidates.push({
    key,
    label: String(candidate.label || path.basename(filePath)),
    kind: String(candidate.kind || path.extname(filePath).replace(".", "") || "file"),
    path: filePath,
    args,
    cwd,
    allowQuickExit: Boolean(candidate.allowQuickExit),
  });
}

function electronRuntimePaths(rootDir = ROOT_DIR) {
  const found = [];
  const direct = path.join(rootDir, "node_modules", "electron", "dist", "electron.exe");
  if (fileExists(direct)) found.push(direct);
  const pnpmRoot = path.join(rootDir, "node_modules", ".pnpm");
  if (directoryExists(pnpmRoot)) {
    for (const entry of fs.readdirSync(pnpmRoot, { withFileTypes: true })) {
      if (!entry.isDirectory() || !/^electron@/i.test(entry.name)) continue;
      const candidate = path.join(pnpmRoot, entry.name, "node_modules", "electron", "dist", "electron.exe");
      if (fileExists(candidate)) found.push(candidate);
    }
  }
  return [...new Set(found.map(item => path.resolve(item)))];
}

function restartRootDirs(primaryRoot = updateInstallRootDir()) {
  const roots = [
    primaryRoot,
    UPDATE_ROOT_DIR,
    PACKAGE_ROOT_DIR,
    ROOT_DIR,
  ];
  if (primaryRoot && path.basename(primaryRoot).toLowerCase() === "a") {
    roots.push(path.dirname(primaryRoot));
  }
  return [...new Set(roots
    .filter(Boolean)
    .map(item => path.resolve(item))
    .filter(directoryExists))];
}

function rootPackagedExePaths(rootDir = ROOT_DIR) {
  try {
    return fs.readdirSync(rootDir, { withFileTypes: true })
      .filter(entry => entry.isFile() && /\.exe$/i.test(entry.name))
      .map(entry => path.join(rootDir, entry.name))
      .filter(filePath => /shu|shuying/i.test(path.basename(filePath)))
      .filter(filePath => !/(setup|install|uninstall|update|patch)/i.test(path.basename(filePath)));
  } catch (_error) {
    return [];
  }
}

function addExplorerRestartCandidate(candidates, targetPath, cwd, label = "Explorer shell open") {
  const explorerPath = explorerExecutablePath();
  if (!fileExists(explorerPath) || !fileExists(targetPath)) return;
  addRestartCandidate(candidates, {
    label,
    kind: "explorer",
    path: explorerPath,
    args: [targetPath],
    cwd,
    allowQuickExit: true,
  });
}

function buildUpdateRestartCandidates(rootDir = updateInstallRootDir()) {
  const candidates = [];
  const candidateRoots = restartRootDirs(rootDir);
  const currentExe = process.execPath ? path.resolve(process.execPath) : "";
  const currentIsElectron = /electron(?:\.exe)?$/i.test(path.basename(currentExe || ""));
  if (currentExe && fileExists(currentExe)) {
    addRestartCandidate(candidates, {
      label: app.isPackaged && !currentIsElectron ? "current packaged app" : "current Electron runtime",
      kind: currentIsElectron ? "electron" : "exe",
      path: currentExe,
      args: currentIsElectron ? [ROOT_DIR] : [],
      cwd: rootDir,
      allowQuickExit: false,
    });
    addExplorerRestartCandidate(candidates, currentExe, rootDir, "Explorer shell open current app");
  }

  for (const restartRoot of candidateRoots) {
    for (const exePath of rootPackagedExePaths(restartRoot)) {
      addRestartCandidate(candidates, {
        label: restartRoot === PACKAGE_ROOT_DIR ? "package root launcher" : "root packaged app",
        kind: "exe",
        path: exePath,
        args: [],
        cwd: restartRoot,
        allowQuickExit: true,
      });
      addExplorerRestartCandidate(candidates, exePath, restartRoot, "Explorer shell open packaged app");
    }
  }

  for (const restartRoot of candidateRoots) {
    for (const electronExe of electronRuntimePaths(restartRoot)) {
      addRestartCandidate(candidates, {
        label: "bundled Electron runtime",
        kind: "electron",
        path: electronExe,
        args: [ROOT_DIR],
        cwd: restartRoot,
        allowQuickExit: false,
      });
    }
  }

  for (const restartRoot of candidateRoots) {
    const startScript = path.join(restartRoot, "scripts", "start-client.ps1");
    if (fileExists(startScript)) {
      addRestartCandidate(candidates, {
        label: "PowerShell start script",
        kind: "powershell",
        path: powershellExecutablePath(),
        args: ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", startScript],
        cwd: restartRoot,
        allowQuickExit: true,
      });
    }

    const startCmd = path.join(restartRoot, "Start-ShuYing-PC.cmd");
    addRestartCandidate(candidates, {
      label: "Start-ShuYing-PC.cmd",
      kind: "cmd",
      path: startCmd,
      args: [],
      cwd: restartRoot,
      allowQuickExit: true,
    });
  }

  return candidates.map(({ key, ...candidate }) => candidate);
}

function assertPatchRootWritable(rootDir) {
  const testPath = path.join(rootDir, `.shuying-update-write-test-${process.pid}-${Date.now()}.tmp`);
  fs.writeFileSync(testPath, "ok", "utf8");
  fs.rmSync(testPath, { force: true });
}

function updatePreflightMessage(report = {}) {
  const blocking = Array.isArray(report.blocking) ? report.blocking : [];
  const text = blocking.length ? blocking.join("；") : "当前电脑没有通过更新安装前检查。";
  return `更新兼容检查未通过：${text}。客户端没有退出，请处理后重新检查更新。`;
}

function preflightPatchUpdate(prepared = {}) {
  const blocking = [];
  const warnings = [];
  const packagePath = path.resolve(String(prepared.packagePath || ""));
  const installRoot = updateInstallRootDir();
  const scriptPath = updatePatchScriptPath();
  const restartCandidates = buildUpdateRestartCandidates(installRoot);

  if (!fileExists(scriptPath)) {
    blocking.push("缺少补丁安装脚本 scripts/apply-update-patch.ps1");
  }
  if (!fileExists(packagePath)) {
    blocking.push("更新包文件不存在或已被安全软件拦截");
  } else if (path.extname(packagePath).toLowerCase() !== ".zip") {
    blocking.push("这个更新包必须是 ZIP 文件");
  }
  if (!fileExists(powershellExecutablePath())) {
    blocking.push("系统 PowerShell 不可用，无法执行补丁安装脚本");
  }
  if (!restartCandidates.length) {
    blocking.push("没有找到可用的软件重启入口");
  }
  try {
    assertPatchRootWritable(installRoot);
  } catch (error) {
    blocking.push(`当前软件目录不可写，请右键以管理员身份运行，或把述影放到非受保护目录后再更新（${String(error?.code || error?.message || error).slice(0, 80)}）`);
  }
  if (/\\Program Files(?: \(x86\))?\\/i.test(installRoot)) {
    warnings.push("软件位于 Program Files，部分 Windows 10 电脑需要管理员权限才能写入补丁文件");
  }

  return {
    ok: blocking.length === 0,
    blocking,
    warnings,
    installRoot,
    scriptPath,
    restartCandidates,
    system: {
      platform: process.platform,
      release: os.release(),
      arch: os.arch(),
      rootDir: ROOT_DIR,
      installRoot,
      scriptPath,
      execPath: process.execPath,
      isPackaged: app.isPackaged,
    },
  };
}

function isZipPatchPackage(prepared = {}) {
  return String(prepared.packageKind || "").toLowerCase() === "patch"
    && path.extname(String(prepared.packagePath || "")).toLowerCase() === ".zip";
}

function readFilePrefix(filePath, maxBytes = 512 * 1024) {
  const handle = fs.openSync(filePath, "r");
  try {
    const stat = fs.fstatSync(handle);
    const length = Math.min(Number(stat.size || 0), maxBytes);
    const buffer = Buffer.alloc(length);
    fs.readSync(handle, buffer, 0, length, 0);
    return buffer.toString("utf8");
  } finally {
    fs.closeSync(handle);
  }
}

function readFileSuffix(filePath, maxBytes = 512 * 1024) {
  const handle = fs.openSync(filePath, "r");
  try {
    const stat = fs.fstatSync(handle);
    const size = Number(stat.size || 0);
    const length = Math.min(size, maxBytes);
    const buffer = Buffer.alloc(length);
    fs.readSync(handle, buffer, 0, length, Math.max(0, size - length));
    return buffer.toString("utf8");
  } finally {
    fs.closeSync(handle);
  }
}

function isDeltaFastCmdPackage(prepared = {}) {
  const packagePath = String(prepared.packagePath || "");
  if (path.extname(packagePath).toLowerCase() !== ".cmd") return false;
  try {
    const prefix = readFilePrefix(packagePath);
    return prefix.includes("__PS_BEGIN__")
      && prefix.includes("__PAYLOAD_BEGIN__")
      && /shuying-delta-fast/i.test(prefix);
  } catch (_error) {
    return false;
  }
}

function isSelfExtractingOnlinePatchCmdPackage(prepared = {}) {
  const packagePath = String(prepared.packagePath || "");
  if (path.extname(packagePath).toLowerCase() !== ".cmd") return false;
  try {
    const prefix = readFilePrefix(packagePath);
    const suffix = readFileSuffix(packagePath);
    return prefix.includes("__PS_BEGIN__")
      && prefix.includes("__PAYLOAD_BEGIN__")
      && suffix.includes("__PAYLOAD_END__")
      && /shuying-online-patch/i.test(prefix)
      && /\$PatchId\s*=/.test(prefix);
  } catch (_error) {
    return false;
  }
}

function isAutoApplyUpdatePackage(prepared = {}) {
  return isZipPatchPackage(prepared)
    || isDeltaFastCmdPackage(prepared)
    || isSelfExtractingOnlinePatchCmdPackage(prepared);
}

function quoteCmdArgument(value) {
  const text = String(value || "");
  if (!text) return '""';
  return `"${text.replace(/%/g, "%%").replace(/"/g, '""')}"`;
}

function quoteProcessArgument(value) {
  const text = String(value || "");
  if (!text) return '""';
  return `"${text.replace(/"/g, '\\"')}"`;
}

function quotePowerShellSingle(value) {
  return `'${String(value || "").replace(/'/g, "''")}'`;
}

function encodedPowerShellCommand(command) {
  return Buffer.from(String(command || ""), "utf16le").toString("base64");
}

function writePatchLauncherFile(launcherPath, args, updaterLogPath, launcherOutputPath) {
  const commandLine = [
    quoteCmdArgument(powershellExecutablePath()),
    ...args.map(quoteCmdArgument),
  ].join(" ");
  const lines = [
    "@echo off",
    "setlocal",
    `>>${quoteCmdArgument(updaterLogPath)} echo [%date% %time%] Patch launcher started.`,
    `${commandLine} >>${quoteCmdArgument(launcherOutputPath)} 2>&1`,
    "set EXITCODE=%ERRORLEVEL%",
    `>>${quoteCmdArgument(updaterLogPath)} echo [%date% %time%] Patch launcher exited with code %EXITCODE%`,
    "exit /b %EXITCODE%",
    "",
  ];
  fs.writeFileSync(launcherPath, lines.join("\r\n"), "utf8");
}

function writePatchWatchdogFile(watchdogPath) {
  const lines = [
    "param(",
    "  [Parameter(Mandatory = $true)][string]$RootDir,",
    "  [Parameter(Mandatory = $true)][string]$PackagePath,",
    "  [Parameter(Mandatory = $true)][string]$PatchScriptPath,",
    "  [Parameter(Mandatory = $true)][string]$RestartPath,",
    "  [Parameter(Mandatory = $true)][int]$MainPid,",
    "  [Parameter(Mandatory = $true)][string]$LogPath,",
    "  [string]$RestartCandidatesPath = \"\",",
    "  [string]$TargetVersion = \"\"",
    ")",
    "",
    "$ErrorActionPreference = \"Stop\"",
    "",
    "function Write-WatchdogLog {",
    "  param([string]$Message)",
    "  try {",
    "    $dir = Split-Path -Parent $LogPath",
    "    if ($dir -and -not (Test-Path -LiteralPath $dir)) {",
    "      New-Item -ItemType Directory -Path $dir -Force | Out-Null",
    "    }",
    "    Add-Content -LiteralPath $LogPath -Encoding UTF8 -Value (\"[{0}] watchdog: {1}\" -f (Get-Date).ToString(\"s\"), $Message)",
    "  } catch { }",
    "}",
    "",
    "function Get-FullPath {",
    "  param([string]$PathValue)",
    "  return [System.IO.Path]::GetFullPath($PathValue)",
    "}",
    "",
    "function Normalize-Version {",
    "  param([string]$Version)",
    "  return (([string]$Version).Trim() -replace '^[vV]', '')",
    "}",
    "",
    "function Read-JsonFileSafe {",
    "  param([string]$FilePath)",
    "  try {",
    "    if (-not (Test-Path -LiteralPath $FilePath -PathType Leaf)) { return $null }",
    "    return Get-Content -LiteralPath $FilePath -Raw -Encoding UTF8 | ConvertFrom-Json",
    "  } catch {",
    "    Write-WatchdogLog (\"json read failed: \" + $FilePath + \"; \" + $_.Exception.Message)",
    "    return $null",
    "  }",
    "}",
    "",
    "function Get-InstalledVersion {",
    "  $packageJson = Read-JsonFileSafe (Join-Path $RootDir \"package.json\")",
    "  if ($packageJson -and $packageJson.version) { return [string]$packageJson.version }",
    "  return \"\"",
    "}",
    "",
    "function Test-TargetVersionInstalled {",
    "  if ([string]::IsNullOrWhiteSpace($TargetVersion)) { return $false }",
    "  $installed = Get-InstalledVersion",
    "  return (Normalize-Version $installed) -eq (Normalize-Version $TargetVersion)",
    "}",
    "",
    "function Wait-ForMainProcessExit {",
    "  param([int]$TimeoutSeconds = 180)",
    "  $process = Get-Process -Id $MainPid -ErrorAction SilentlyContinue",
    "  if (-not $process) { return $true }",
    "  try { Wait-Process -Id $MainPid -Timeout $TimeoutSeconds -ErrorAction SilentlyContinue } catch { }",
    "  return -not [bool](Get-Process -Id $MainPid -ErrorAction SilentlyContinue)",
    "}",
    "",
    "function Test-ShuYingClientProcess {",
    "  param([object]$ProcessInfo, [string]$RootPath)",
    "  try {",
    "    $rootFull = (Get-FullPath $RootPath).TrimEnd('\\')",
    "    $exePath = [string]$ProcessInfo.ExecutablePath",
    "    $commandLine = [string]$ProcessInfo.CommandLine",
    "    $name = [string]$ProcessInfo.Name",
    "    if ([string]::IsNullOrWhiteSpace($name) -and -not [string]::IsNullOrWhiteSpace($exePath)) {",
    "      $name = [System.IO.Path]::GetFileName($exePath)",
    "    }",
    "    $exeUnderRoot = $false",
    "    if (-not [string]::IsNullOrWhiteSpace($exePath)) {",
    "      $exeFull = Get-FullPath $exePath",
    "      $exeUnderRoot = $exeFull.Equals($rootFull, [System.StringComparison]::OrdinalIgnoreCase) -or $exeFull.StartsWith($rootFull + '\\', [System.StringComparison]::OrdinalIgnoreCase)",
    "    }",
    "    $commandMentionsRoot = -not [string]::IsNullOrWhiteSpace($commandLine) -and $commandLine.IndexOf($rootFull, [System.StringComparison]::OrdinalIgnoreCase) -ge 0",
    "    $looksLikeClient = $name -match '(?i)electron\\.exe|shuying|shu-ying'",
    "    return [bool]($looksLikeClient -and ($exeUnderRoot -or $commandMentionsRoot))",
    "  } catch {",
    "    Write-WatchdogLog (\"process inspection failed: \" + $_.Exception.Message)",
    "    return $false",
    "  }",
    "}",
    "",
    "function Get-ShuYingClientProcesses {",
    "  param([string]$RootPath)",
    "  try {",
    "    return @(Get-CimInstance Win32_Process | Where-Object { Test-ShuYingClientProcess -ProcessInfo $_ -RootPath $RootPath })",
    "  } catch {",
    "    Write-WatchdogLog (\"client process scan failed: \" + $_.Exception.Message)",
    "    return @()",
    "  }",
    "}",
    "",
    "function Wait-ShuYingClientStarted {",
    "  param([string]$RootPath, [int]$TimeoutSeconds = 15)",
    "  $deadline = (Get-Date).AddSeconds($TimeoutSeconds)",
    "  do {",
    "    $matches = @(Get-ShuYingClientProcesses -RootPath $RootPath)",
    "    if ($matches.Count -gt 0) {",
    "      Write-WatchdogLog (\"client observed after update: \" + (($matches | Select-Object -First 3 | ForEach-Object { \"{0}:{1}\" -f $_.ProcessId, $_.Name }) -join \" | \"))",
    "      return $true",
    "    }",
    "    Start-Sleep -Milliseconds 700",
    "  } while ((Get-Date) -lt $deadline)",
    "  return $false",
    "}",
    "",
    "function Get-PowerShellPath {",
    "  $systemRoot = $env:SystemRoot",
    "  if ([string]::IsNullOrWhiteSpace($systemRoot)) { $systemRoot = \"C:\\Windows\" }",
    "  $candidate = Join-Path $systemRoot \"System32\\WindowsPowerShell\\v1.0\\powershell.exe\"",
    "  if (Test-Path -LiteralPath $candidate -PathType Leaf) { return $candidate }",
    "  return \"powershell.exe\"",
    "}",
    "",
    "function ConvertTo-ProcessArgument {",
    "  param([string]$Value)",
    "  return '\"' + ([string]$Value).Replace('\"', '\\\"') + '\"'",
    "}",
    "",
    "function Invoke-PatchApply {",
    "  $patchScriptFull = Get-FullPath $PatchScriptPath",
    "  if (-not (Test-Path -LiteralPath $patchScriptFull -PathType Leaf)) { throw \"Patch script not found: $patchScriptFull\" }",
    "  $arguments = @(",
    "    \"-NoProfile\",",
    "    \"-ExecutionPolicy\",",
    "    \"Bypass\",",
    "    \"-File\",",
    "    $patchScriptFull,",
    "    \"-RootDir\",",
    "    (Get-FullPath $RootDir),",
    "    \"-PackagePath\",",
    "    (Get-FullPath $PackagePath),",
    "    \"-RestartPath\",",
    "    (Get-FullPath $RestartPath),",
    "    \"-MainPid\",",
    "    ([string]$MainPid),",
    "    \"-LogPath\",",
    "    (Get-FullPath $LogPath)",
    "  )",
    "  if (-not [string]::IsNullOrWhiteSpace($RestartCandidatesPath)) {",
    "    $arguments += @(\"-RestartCandidatesPath\", (Get-FullPath $RestartCandidatesPath))",
    "  }",
    "  $argumentText = ($arguments | ForEach-Object { ConvertTo-ProcessArgument $_ }) -join \" \"",
    "  Write-WatchdogLog (\"starting patch script: \" + $patchScriptFull)",
    "  $process = Start-Process -FilePath (Get-PowerShellPath) -ArgumentList $argumentText -WorkingDirectory (Get-FullPath $RootDir) -WindowStyle Hidden -PassThru -Wait",
    "  return [int]$process.ExitCode",
    "}",
    "",
    "try {",
    "  $rootFull = Get-FullPath $RootDir",
    "  Write-WatchdogLog (\"started; root=\" + $rootFull + \"; package=\" + (Get-FullPath $PackagePath) + \"; target=\" + $TargetVersion + \"; mainPid=\" + $MainPid)",
    "  if (-not (Wait-ForMainProcessExit -TimeoutSeconds 180)) {",
    "    throw \"Main process did not exit in time; update was not applied.\"",
    "  }",
    "  Write-WatchdogLog \"main process exited; applying update.\"",
    "  $exitCode = Invoke-PatchApply",
    "  Write-WatchdogLog (\"patch script exited with code \" + $exitCode)",
    "  if (Test-TargetVersionInstalled) {",
    "    Write-WatchdogLog (\"target version installed: \" + (Get-InstalledVersion))",
    "    if (-not (Wait-ShuYingClientStarted -RootPath $rootFull -TimeoutSeconds 15)) {",
    "      Write-WatchdogLog \"client was not observed within 15 seconds; restart prompt should be visible if automatic restart failed.\"",
    "    }",
    "  }",
    "  exit $exitCode",
    "} catch {",
    "  Write-WatchdogLog (\"failed: \" + $_.Exception.Message)",
    "  exit 1",
    "}",
    "",
  ];
  fs.writeFileSync(watchdogPath, lines.join("\r\n"), "utf8");
}

function startPowerShellHandoff(scriptPath, args, updaterLogPath, workingDir = updateInstallRootDir()) {
  const launcherWorkingDir = directoryExists(workingDir) ? workingDir : ROOT_DIR;
  const argumentLine = args.map(quoteProcessArgument).join(" ");
  const command = [
    "$ErrorActionPreference='Stop'",
    `$arguments=${quotePowerShellSingle(argumentLine)}`,
    `Start-Process -FilePath ${quotePowerShellSingle(powershellExecutablePath())} -ArgumentList $arguments -WorkingDirectory ${quotePowerShellSingle(launcherWorkingDir)} -WindowStyle Hidden`,
  ].join("; ");
  const result = spawnSync(powershellExecutablePath(), [
    "-NoProfile",
    "-ExecutionPolicy",
    "Bypass",
    "-EncodedCommand",
    encodedPowerShellCommand(command),
  ], {
    cwd: launcherWorkingDir,
    encoding: "utf8",
    windowsHide: true,
  });
  if (result.error || result.status !== 0) {
    const detail = [
      result.error ? result.error.message : "",
      result.stderr ? String(result.stderr).trim() : "",
      result.stdout ? String(result.stdout).trim() : "",
    ].filter(Boolean).join(" | ");
    fs.appendFileSync(updaterLogPath, `[${new Date().toISOString()}] Failed to start PowerShell handoff: ${detail}\n`, "utf8");
    throw new Error(`Update watchdog handoff did not start: ${detail || `exit ${result.status}`}`);
  }
  fs.appendFileSync(updaterLogPath, `[${new Date().toISOString()}] PowerShell handoff completed: ${scriptPath}; cwd=${launcherWorkingDir}\n`, "utf8");
}

function writeCmdPackageLauncherFile(launcherPath, packagePath, targetRuntime, updaterLogPath, launcherOutputPath) {
  const commandLine = [
    "call",
    quoteCmdArgument(packagePath),
    quoteCmdArgument(targetRuntime),
  ].join(" ");
  const lines = [
    "@echo off",
    "setlocal",
    `>>${quoteCmdArgument(updaterLogPath)} echo [%date% %time%] Cmd package launcher started.`,
    `${commandLine} >>${quoteCmdArgument(launcherOutputPath)} 2>&1`,
    "set EXITCODE=%ERRORLEVEL%",
    `>>${quoteCmdArgument(updaterLogPath)} echo [%date% %time%] Cmd package launcher exited with code %EXITCODE%`,
    "exit /b %EXITCODE%",
    "",
  ];
  fs.writeFileSync(launcherPath, lines.join("\r\n"), "utf8");
}

function writeOnlinePatchCmdLauncherFile(launcherPath, packagePath, targetRuntime, updaterLogPath, launcherOutputPath) {
  const runnerPath = path.join(path.dirname(launcherPath), "shuying-online-patch-runner.ps1");
  const runner = [
    '$ErrorActionPreference = "Stop"',
    `$packagePath = ${quotePowerShellSingle(packagePath)}`,
    `$targetRuntime = ${quotePowerShellSingle(targetRuntime)}`,
    "$raw = [IO.File]::ReadAllText($packagePath, [Text.Encoding]::UTF8)",
    "$psBegin = $raw.LastIndexOf('__PS_BEGIN__')",
    "$psEnd = $raw.LastIndexOf('__PS_END__')",
    "if ($psBegin -lt 0 -or $psEnd -le $psBegin) { throw 'Online patch script block not found.' }",
    "$ps = $raw.Substring($psBegin + '__PS_BEGIN__'.Length, $psEnd - $psBegin - '__PS_BEGIN__'.Length)",
    '$ps = $ps.Replace(\'$begin = $raw.IndexOf("__PAYLOAD_BEGIN__")\', \'$begin = $raw.LastIndexOf("__PAYLOAD_BEGIN__")\')',
    '$ps = $ps.Replace(\'$begin=$raw.IndexOf("__PAYLOAD_BEGIN__")\', \'$begin=$raw.LastIndexOf("__PAYLOAD_BEGIN__")\')',
    '$ps = $ps.Replace(\'$end = $raw.IndexOf("__PAYLOAD_END__")\', \'$end = $raw.LastIndexOf("__PAYLOAD_END__")\')',
    '$ps = $ps.Replace(\'$end=$raw.IndexOf("__PAYLOAD_END__")\', \'$end=$raw.LastIndexOf("__PAYLOAD_END__")\')',
    "$tmp = Join-Path $env:TEMP ('shuying-online-patch-direct-' + [guid]::NewGuid() + '.ps1')",
    "[IO.File]::WriteAllText($tmp, $ps, [Text.Encoding]::UTF8)",
    `& ${quotePowerShellSingle(powershellExecutablePath())} -NoProfile -ExecutionPolicy Bypass -File $tmp -Self $packagePath -TargetRuntime $targetRuntime`,
    "exit $LASTEXITCODE",
    "",
  ].join("\r\n");
  fs.writeFileSync(runnerPath, runner, "utf8");
  const commandLine = [
    quoteCmdArgument(powershellExecutablePath()),
    "-NoProfile",
    "-ExecutionPolicy",
    "Bypass",
    "-File",
    quoteCmdArgument(runnerPath),
  ].join(" ");
  const lines = [
    "@echo off",
    "setlocal",
    `>>${quoteCmdArgument(updaterLogPath)} echo [%date% %time%] Online patch launcher started.`,
    `${commandLine} >>${quoteCmdArgument(launcherOutputPath)} 2>&1`,
    "set EXITCODE=%ERRORLEVEL%",
    `>>${quoteCmdArgument(updaterLogPath)} echo [%date% %time%] Online patch launcher exited with code %EXITCODE%`,
    "exit /b %EXITCODE%",
    "",
  ];
  fs.writeFileSync(launcherPath, lines.join("\r\n"), "utf8");
}

function startPatchLauncher(launcherPath, updaterLogPath, workingDir = updateInstallRootDir()) {
  const launcherWorkingDir = directoryExists(workingDir) ? workingDir : ROOT_DIR;
  const command = [
    "$ErrorActionPreference='Stop'",
    `Start-Process -FilePath ${quotePowerShellSingle(launcherPath)} -WorkingDirectory ${quotePowerShellSingle(launcherWorkingDir)} -WindowStyle Hidden`,
  ].join("; ");
  const result = spawnSync(powershellExecutablePath(), [
    "-NoProfile",
    "-ExecutionPolicy",
    "Bypass",
    "-EncodedCommand",
    encodedPowerShellCommand(command),
  ], {
    cwd: launcherWorkingDir,
    encoding: "utf8",
    windowsHide: true,
  });
  if (result.error || result.status !== 0) {
    const detail = [
      result.error ? result.error.message : "",
      result.stderr ? String(result.stderr).trim() : "",
      result.stdout ? String(result.stdout).trim() : "",
    ].filter(Boolean).join(" | ");
    fs.appendFileSync(updaterLogPath, `[${new Date().toISOString()}] Failed to start patch launcher: ${detail}\n`, "utf8");
    throw new Error(`补丁启动器没有启动成功：${detail || `exit ${result.status}`}`);
  }
  fs.appendFileSync(updaterLogPath, `[${new Date().toISOString()}] Patch launcher handoff completed: ${launcherPath}; cwd=${launcherWorkingDir}\n`, "utf8");
}

function scheduleUpdateQuit(delayMs = 6000) {
  setTimeout(() => {
    app.quit();
    setTimeout(() => {
      app.exit(0);
    }, 4000);
  }, delayMs);
}

function launchPatchUpdater(prepared = {}) {
  const compatibility = preflightPatchUpdate(prepared);
  if (!compatibility.ok) throw new Error(updatePreflightMessage(compatibility));
  const installRoot = compatibility.installRoot || updateInstallRootDir();
  const scriptPath = compatibility.scriptPath || updatePatchScriptPath();
  const restartPath = path.join(installRoot, "Start-ShuYing-PC.cmd");

  const updaterLogPath = updatePatchLogPath();
  const restartCandidatesPath = updateRestartCandidatesPath();
  const watchdogPath = updatePatchWatchdogPath();
  const targetVersion = String(prepared.packageToVersion || prepared.latestVersion || "").trim();
  fs.writeFileSync(restartCandidatesPath, JSON.stringify(compatibility.restartCandidates, null, 2), "utf8");
  const args = [
    "-NoProfile",
    "-ExecutionPolicy",
    "Bypass",
    "-File",
    watchdogPath,
    "-RootDir",
    installRoot,
    "-PackagePath",
    prepared.packagePath,
    "-PatchScriptPath",
    scriptPath,
    "-RestartPath",
    restartPath,
    "-MainPid",
    String(process.pid),
    "-LogPath",
    updaterLogPath,
    "-RestartCandidatesPath",
    restartCandidatesPath,
  ];
  if (targetVersion) {
    args.push("-TargetVersion", targetVersion);
  }
  fs.appendFileSync(updaterLogPath, [
    `[${new Date().toISOString()}] Launching patch updater via watchdog handoff for ${prepared.packagePath}`,
    `installRoot=${installRoot}`,
    `resourcesRoot=${ROOT_DIR}`,
    `scriptPath=${scriptPath}`,
    `execPath=${process.execPath}`,
    `restartCandidatesPath=${restartCandidatesPath}`,
    `watchdogPath=${watchdogPath}`,
    `targetVersion=${targetVersion}`,
    `restartCandidates=${compatibility.restartCandidates.map(item => `${item.kind}:${item.path}`).join(" | ")}`,
    `warnings=${compatibility.warnings.join(" | ")}`,
    "",
  ].join("\n"), "utf8");
  writePatchWatchdogFile(watchdogPath);
  startPowerShellHandoff(watchdogPath, args, updaterLogPath, installRoot);

  const restartDelayMs = 2500;
  scheduleUpdateQuit(restartDelayMs);

  return {
    scheduledApply: true,
    updaterLogPath,
    launcherPath: watchdogPath,
    watchdogPath,
    restartDelayMs,
    compatibility,
  };
}

function preflightDeltaFastCmdUpdate(prepared = {}) {
  const blocking = [];
  const warnings = [];
  const packagePath = path.resolve(String(prepared.packagePath || ""));
  const runtimeRoot = updateInstallRootDir();

  if (!fileExists(packagePath)) {
    blocking.push("Update command package is missing or was blocked by security software");
  } else if (path.extname(packagePath).toLowerCase() !== ".cmd") {
    blocking.push("Delta fast update package must be a .cmd file");
  } else if (!isDeltaFastCmdPackage({ packagePath })) {
    blocking.push("Command package is not a recognized ShuYing delta fast patch");
  }
  if (!fileExists(powershellExecutablePath())) {
    blocking.push("System PowerShell is unavailable");
  }
  if (!runtimeExecutablePath(runtimeRoot)) {
    blocking.push("Cannot find ShuYing runtime executable under the current install root");
  }
  if (!fileExists(path.join(runtimeRoot, "resources", "app.asar"))) {
    blocking.push("Cannot find ShuYing runtime resources under the current install root");
  }
  try {
    assertPatchRootWritable(runtimeRoot);
  } catch (error) {
    warnings.push(`Runtime directory may need administrator permission: ${String(error?.code || error?.message || error).slice(0, 80)}`);
  }

  return {
    ok: blocking.length === 0,
    blocking,
    warnings,
    installRoot: runtimeRoot,
    runtimeRoot,
    packagePath,
    system: {
      platform: process.platform,
      release: os.release(),
      arch: os.arch(),
      rootDir: ROOT_DIR,
      installRoot: runtimeRoot,
      execPath: process.execPath,
      isPackaged: app.isPackaged,
    },
  };
}

function preflightOnlinePatchCmdUpdate(prepared = {}) {
  const blocking = [];
  const warnings = [];
  const packagePath = path.resolve(String(prepared.packagePath || ""));
  const runtimeRoot = updateInstallRootDir();

  if (!fileExists(packagePath)) {
    blocking.push("Online update command package is missing or was blocked by security software");
  } else if (path.extname(packagePath).toLowerCase() !== ".cmd") {
    blocking.push("Online update package must be a .cmd file");
  } else if (!isSelfExtractingOnlinePatchCmdPackage({ packagePath })) {
    blocking.push("Command package is not a recognized ShuYing online patch");
  }
  if (!fileExists(powershellExecutablePath())) {
    blocking.push("System PowerShell is unavailable");
  }
  if (!runtimeExecutablePath(runtimeRoot)) {
    blocking.push("Cannot find ShuYing runtime executable under the current install root");
  }
  if (!fileExists(path.join(runtimeRoot, "resources", "app.asar"))) {
    blocking.push("Cannot find ShuYing runtime resources under the current install root");
  }
  try {
    assertPatchRootWritable(runtimeRoot);
  } catch (error) {
    warnings.push(`Runtime directory may need administrator permission: ${String(error?.code || error?.message || error).slice(0, 80)}`);
  }

  return {
    ok: blocking.length === 0,
    blocking,
    warnings,
    installRoot: runtimeRoot,
    runtimeRoot,
    packagePath,
    system: {
      platform: process.platform,
      release: os.release(),
      arch: os.arch(),
      rootDir: ROOT_DIR,
      installRoot: runtimeRoot,
      execPath: process.execPath,
      isPackaged: app.isPackaged,
    },
  };
}

function launchDeltaFastCmdUpdater(prepared = {}) {
  const compatibility = preflightDeltaFastCmdUpdate(prepared);
  if (!compatibility.ok) throw new Error(updatePreflightMessage(compatibility));

  const updaterLogPath = updatePatchLogPath();
  const launcherPath = updatePatchLauncherPath();
  const launcherOutputPath = updatePatchLauncherOutputPath();
  const packagePath = compatibility.packagePath;
  const runtimeRoot = compatibility.runtimeRoot;
  fs.appendFileSync(updaterLogPath, [
    `[${new Date().toISOString()}] Launching delta fast cmd package via handoff launcher for ${packagePath}`,
    `runtimeRoot=${runtimeRoot}`,
    `resourcesRoot=${ROOT_DIR}`,
    `execPath=${process.execPath}`,
    `launcherPath=${launcherPath}`,
    `launcherOutputPath=${launcherOutputPath}`,
    `warnings=${compatibility.warnings.join(" | ")}`,
    "",
  ].join("\n"), "utf8");
  writeCmdPackageLauncherFile(launcherPath, packagePath, runtimeRoot, updaterLogPath, launcherOutputPath);
  startPatchLauncher(launcherPath, updaterLogPath, path.dirname(packagePath));

  const restartDelayMs = 1500;
  scheduleUpdateQuit(restartDelayMs);

  return {
    scheduledApply: true,
    updaterLogPath,
    launcherPath,
    launcherOutputPath,
    restartDelayMs,
    compatibility,
  };
}

function launchOnlinePatchCmdUpdater(prepared = {}) {
  const compatibility = preflightOnlinePatchCmdUpdate(prepared);
  if (!compatibility.ok) throw new Error(updatePreflightMessage(compatibility));

  const updaterLogPath = updatePatchLogPath();
  const launcherPath = updatePatchLauncherPath();
  const launcherOutputPath = updatePatchLauncherOutputPath();
  const packagePath = compatibility.packagePath;
  const runtimeRoot = compatibility.runtimeRoot;

  fs.appendFileSync(updaterLogPath, [
    `[${new Date().toISOString()}] Launching online command patch updater via handoff launcher for ${packagePath}`,
    `runtimeRoot=${runtimeRoot}`,
    `resourcesRoot=${ROOT_DIR}`,
    `execPath=${process.execPath}`,
    `launcherPath=${launcherPath}`,
    `launcherOutputPath=${launcherOutputPath}`,
    `warnings=${compatibility.warnings.join(" | ")}`,
    "",
  ].join("\n"), "utf8");
  writeOnlinePatchCmdLauncherFile(launcherPath, packagePath, runtimeRoot, updaterLogPath, launcherOutputPath);
  startPatchLauncher(launcherPath, updaterLogPath, path.dirname(packagePath));

  const restartDelayMs = 1500;
  scheduleUpdateQuit(restartDelayMs);

  return {
    scheduledApply: true,
    updaterLogPath,
    launcherPath,
    launcherOutputPath,
    restartDelayMs,
    compatibility,
  };
}

async function openUpdateDownload(input = {}) {
  if (!UPDATE_INSTALL_ENABLED) {
    throw new Error(UPDATE_INSTALL_DISABLED_MESSAGE);
  }
  const prepared = await prepareUpdatePackage({ ...input, progressMode: "foreground" });
  if (isAutoApplyUpdatePackage(prepared)) {
    const compatibility = isDeltaFastCmdPackage(prepared)
      ? preflightDeltaFastCmdUpdate(prepared)
      : isSelfExtractingOnlinePatchCmdPackage(prepared)
        ? preflightOnlinePatchCmdUpdate(prepared)
        : preflightPatchUpdate(prepared);
    if (!compatibility.ok) throw new Error(updatePreflightMessage(compatibility));
    return { ...prepared, readyToApply: true, compatibility };
  }
  return { ...prepared, readyToOpen: true };
}

async function applyPreparedUpdate(input = {}) {
  if (!UPDATE_INSTALL_ENABLED) {
    throw new Error(UPDATE_INSTALL_DISABLED_MESSAGE);
  }
  const prepared = await prepareUpdatePackage({ ...input, progressMode: "foreground" });
  if (isZipPatchPackage(prepared)) {
    return { ...prepared, ...launchPatchUpdater(prepared), opened: prepared.packagePath };
  }
  if (isDeltaFastCmdPackage(prepared)) {
    return { ...prepared, ...launchDeltaFastCmdUpdater(prepared), opened: prepared.packagePath };
  }
  if (isSelfExtractingOnlinePatchCmdPackage(prepared)) {
    return { ...prepared, ...launchOnlinePatchCmdUpdater(prepared), opened: prepared.packagePath };
  }
  const result = await shell.openPath(prepared.packagePath);
  if (result) throw new Error(result);
  return { ...prepared, opened: prepared.packagePath };
}

async function prepareBackgroundUpdateDownload(input = {}) {
  if (!UPDATE_INSTALL_ENABLED) return updateInfoPayload(readUpdateSettings());
  const baseSettings = readUpdateSettings();
  const baseResult = baseSettings.lastResult && typeof baseSettings.lastResult === "object" ? baseSettings.lastResult : {};
  try {
    const prepared = await prepareUpdatePackage({ ...baseResult, ...(input || {}), progressMode: "background" });
    const latestSettings = readUpdateSettings();
    const readyResult = {
      ...(latestSettings.lastResult || baseResult),
      backgroundDownloadStatus: "ready",
      backgroundPackagePath: prepared.packagePath,
      backgroundDownloadedAt: new Date().toISOString(),
      backgroundSha256Verified: prepared.sha256Verified,
      backgroundSha256: prepared.sha256,
      backgroundError: "",
    };
    const saved = writeUpdateSettings({ ...latestSettings, lastResult: readyResult });
    return updateInfoPayload(saved, readyResult);
  } catch (error) {
    const latestSettings = readUpdateSettings();
    const errorResult = {
      ...(latestSettings.lastResult || baseResult),
      backgroundDownloadStatus: "error",
      backgroundPackagePath: "",
      backgroundDownloadedAt: "",
      backgroundSha256Verified: false,
      backgroundSha256: "",
      backgroundError: String(error && error.message ? error.message : error),
    };
    const saved = writeUpdateSettings({ ...latestSettings, lastResult: errorResult });
    return updateInfoPayload(saved, errorResult);
  }
}

function appendBridgeLog(chunk) {
  if (!bridgeLog) bridgeLog = userLogPath();
  fs.appendFile(bridgeLog, redactLogText(chunk), () => {});
}

function getBridgeController() {
  if (!bridgeController) {
    bridgeController = createBridgeController({
      rootDir: ROOT_DIR,
      installRootDir: PACKAGE_ROOT_DIR,
      env: { ...process.env },
      dataDir: PORTABLE_LAYOUT.data,
      host: BRIDGE_HOST,
      port: CONFIGURED_BRIDGE_PORT || 0,
      logPath: userLogPath(),
      onLog: label => {
        if (label === "exit") {
          // A stream can fail just before Node observes the child exit.  Drop
          // the readiness promise here; the next request will start a fresh
          // bridge and its startup recovery will reconcile orphaned tasks.
          bridgeReadyPromise = null;
        }
      },
    });
  }
  return bridgeController;
}

function bridgeIsRunning() {
  const processRef = bridgeController && bridgeController.process;
  return Boolean(processRef && processRef.exitCode === null);
}

function stopBridgeForQuit() {
  if (!bridgeController || !bridgeIsRunning()) {
    bridgeShutdownComplete = true;
    return Promise.resolve();
  }
  if (!bridgeShutdownPromise) {
    bridgeShutdownPromise = bridgeController.stop().finally(() => {
      bridgeShutdownComplete = true;
      bridgeShutdownPromise = null;
    });
  }
  return bridgeShutdownPromise;
}

async function startBridge() {
  const controller = getBridgeController();
  // Do not trust a resolved readiness promise after the child has exited.
  // This closes the ECONNRESET -> stale-port race during task-stream
  // reconciliation and makes the recovery request reach a live bridge.
  if (!bridgeIsRunning()) bridgeReadyPromise = null;
  if (!bridgeReadyPromise) {
    let readinessPromise;
    readinessPromise = controller
      .waitForReady()
      .then(health => {
        activeBridgePort = controller.port;
        if (controller.runtimeIntegrityReport?.ok === true) {
          runtimeIntegrityRepairState = { required: false, error: "" };
        }
        return health;
      })
      .catch(error => {
        // An older readiness attempt must not clear a newer restart that was
        // created after the child exited.
        if (bridgeReadyPromise === readinessPromise) bridgeReadyPromise = null;
        const integrity = controller.runtimeIntegrityReport;
        if (integrity && integrity.enforced && integrity.ok === false) {
          runtimeIntegrityRepairState = {
            required: true,
            error: String(integrity.error || error?.message || "").slice(0, 1000),
          };
        }
        appendBridgeLog(`[${new Date().toISOString()}] bridge ready failed: ${error.message}\n`);
        throw error;
      });
    bridgeReadyPromise = readinessPromise;
  }
  return bridgeReadyPromise;
}

let startupWarningsShown = false;

function startupWarningMessage() {
  const warnings = STARTUP_WARNINGS.slice(0, 3);
  const reasonLines = warnings.map((warning, index) => `${index + 1}. ${warning.reason}`);
  const actionLines = [];
  for (const warning of warnings) {
    for (const action of warning.actions || []) {
      if (!actionLines.includes(action)) actionLines.push(action);
    }
  }
  const detailLines = warnings.map(warning => warning.detail).filter(Boolean);
  return {
    title: "述影已自动处理一个启动问题",
    message: [
      "为什么会这样：",
      ...reasonLines,
      "",
      "怎么解决：",
      ...actionLines.map((item, index) => `${index + 1}. ${item}`),
      "",
      `诊断日志：${crashLogPath()}`,
    ].join("\n"),
    detail: detailLines.join("\n\n"),
  };
}

function showStartupWarnings(win) {
  if (startupWarningsShown || !STARTUP_WARNINGS.length || process.env.SHUYING_ELECTRON_CLIENT_SMOKE === "1") {
    return;
  }
  startupWarningsShown = true;
  const warning = startupWarningMessage();
  void dialog.showMessageBox(win || mainWindow, {
    type: "warning",
    title: warning.title,
    message: warning.message,
    detail: warning.detail,
    buttons: ["我知道了", "打开诊断日志", "打开软件目录"],
    defaultId: 0,
    cancelId: 0,
    noLink: true,
  }).then(result => {
    if (result.response === 1) {
      void shell.openPath(crashLogPath());
    } else if (result.response === 2) {
      void shell.openPath(ROOT_DIR);
    }
  }).catch(error => {
    writeStartupDiagnostic("failed to show startup warning", error);
  });
}

function createWindow(options = {}) {
  const win = new BrowserWindow({
    width: 1440,
    height: 920,
    minWidth: 1024,
    minHeight: 760,
    title: "述影AI",
    frame: false,
    autoHideMenuBar: true,
    backgroundColor: STARTUP_BACKGROUND_COLOR,
    icon: APP_ICON_PATH,
    paintWhenInitiallyHidden: true,
    show: false,
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      devTools: !app.isPackaged,
      webSecurity: true,
      allowRunningInsecureContent: false,
      navigateOnDragDrop: false,
      additionalArguments: [`--shuying-bridge-port=${activeBridgePort}`],
    },
  });
  mainWindow = win;
  if (secondInstanceFocusPending) {
    secondInstanceFocusPending = false;
    if (win.isMinimized()) win.restore();
    if (!win.isVisible()) win.show();
    win.focus();
  }

  win.webContents.session.setPermissionRequestHandler((_webContents, _permission, callback) => {
    callback(false);
  });
  win.webContents.session.setPermissionCheckHandler(() => false);

  let startupWarningsRequested = false;
  const revealWindow = () => {
    if (options.show === false || win.isDestroyed()) return;
    win.setBackgroundColor(STARTUP_BACKGROUND_COLOR);
    if (!win.isVisible()) win.show();
    if (!startupWarningsRequested) {
      startupWarningsRequested = true;
      showStartupWarnings(win);
    }
  };

  win.once("ready-to-show", () => {
    // Keep the window hidden until the local startup screen has loaded.
    // Showing on Electron's first ready-to-show event can expose a white
    // Chromium surface for a frame on some Windows machines.
  });
  win.webContents.once("did-finish-load", () => {
    if (win.isDestroyed()) return;
    void win.webContents.executeJavaScript(RENDERER_STARTUP_READY_SCRIPT, true)
      .catch(error => {
        writeStartupDiagnostic("renderer startup readiness check failed", error);
      })
      .finally(() => {
        revealWindow();
        recordStartupMilestone("rendererOperable");
        if (magineCanvasReadyState !== "pending" && !win.isDestroyed()) {
          win.webContents.send(MAGINE_CANVAS_READY_CHANNEL, magineCanvasReadyPayload());
        }
      });
  });
  win.webContents.setWindowOpenHandler(({ url }) => {
    void openExternalUrl(url).catch(error => {
      writeStartupDiagnostic("failed to open external url", error, { url });
    });
    return { action: "deny" };
  });
  win.webContents.on("will-navigate", (event, url) => {
    if (isTrustedRendererUrl(url)) return;
    event.preventDefault();
    void openExternalUrl(url).catch(error => {
      writeStartupDiagnostic("blocked renderer navigation", error, { url });
    });
  });
  if (app.isPackaged) {
    win.webContents.on("before-input-event", (event, input) => {
      const key = String(input && input.key || "").toLowerCase();
      const blocked =
        key === "f12"
        || ((input.control || input.meta) && input.shift && (key === "i" || key === "j" || key === "c"))
        || ((input.control || input.meta) && key === "r");
      if (blocked) event.preventDefault();
    });
  }
  win.webContents.on("did-fail-load", (_event, code, description, _validatedUrl, isMainFrame) => {
    if (!isMainFrame) return;
    const error = new Error(`界面加载失败：${code} ${description}`);
    showUserFacingFatalError(error, "界面文件加载");
  });
  win.webContents.on("render-process-gone", (_event, details) => {
    const reason = details && details.reason ? details.reason : "unknown";
    const exitCode = details && details.exitCode !== undefined ? details.exitCode : "";
    const error = new Error(`界面进程异常退出：${reason}${exitCode !== "" ? ` (${exitCode})` : ""}`);
    showUserFacingFatalError(error, "界面渲染进程");
  });
  win.once("closed", () => {
    disposeAllBrowserOverlays();
    if (mainWindow === win) mainWindow = null;
  });
  win.loadFile(UI_ENTRY, {
    query: {
      v: APP_VERSION,
      boot: String(Date.now()),
    },
  }).catch(error => {
    showUserFacingFatalError(error, "界面文件加载");
  });
  return win;
}

function waitForWindowLoad(win, timeoutMs = 15000) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error("Electron window did not finish loading in time.")), timeoutMs);
    win.webContents.once("did-finish-load", () => {
      clearTimeout(timer);
      resolve();
    });
    win.webContents.once("did-fail-load", (_event, code, description) => {
      clearTimeout(timer);
      reject(new Error(`Electron window failed to load: ${code} ${description}`));
    });
  });
}

async function bridgeFetch(route, options = {}) {
  await startBridge();
  const method = String(options.method || "GET").toUpperCase();
  const timeoutMs = bridgeTimeoutForRoute(route, options.timeoutMs, method);
  return getBridgeController().request(route, {
    method,
    body: options.body ? JSON.parse(options.body) : null,
    timeoutMs,
    headers: options.headers || null,
  });
}

function bridgeTimeoutForRoute(route, requestedTimeoutMs, method = "GET") {
  const explicit = Number(requestedTimeoutMs);
  if (requestedTimeoutMs !== undefined && requestedTimeoutMs !== null && Number.isFinite(explicit) && explicit >= 0) {
    return explicit;
  }
  const normalizedMethod = String(method || "GET").toUpperCase();
  const matched = BRIDGE_ROUTE_TIMEOUTS.find(item => (
    item.pattern.test(String(route || ""))
    && (!item.method || item.method === normalizedMethod)
  ));
  return matched ? matched.timeoutMs : undefined;
}

async function bridgeStream(route, options = {}) {
  await startBridge();
  const method = String(options.method || "GET").toUpperCase();
  const timeoutMs = bridgeTimeoutForRoute(route, options.timeoutMs, method);
  return getBridgeController().requestStream(route, {
    method,
    body: options.body ? JSON.parse(options.body) : null,
    timeoutMs,
    onEvent: options.onEvent,
  });
}

function serializeBridgeError(error, route = "") {
  const occurredAt = new Date().toISOString();
  const feedbackCode = `SY-DIAG-${occurredAt.replace(/\D/g, "").slice(0, 14)}-${crypto.randomBytes(3).toString("hex").toUpperCase()}`;
  const message = redactLogText(String((error && error.message) || error || "Bridge request failed."));
  const statusCode = Number(error && error.statusCode ? error.statusCode : 0) || 0;
  const safeRoute = String(route || "").split("?")[0];
  const candidateCode = error && typeof error === "object"
    ? error.code || error.authCode || error.payload?.code || error.payload?.auth_code || ""
    : "";
  const normalizedCode = String(candidateCode || "").trim();
  const code = ["invalid_credentials", "auth_session_rejected", "auth_server_unavailable"].includes(normalizedCode)
    ? normalizedCode
    : "";
  appendBridgeLog(`[${occurredAt}] ${feedbackCode} bridge request failed route=${safeRoute || "unknown"} status=${statusCode || "local"} message=${message}\n`);
  return {
    message,
    statusCode,
    payload: error && error.payload ? redactLogValue(error.payload) : null,
    code,
    feedbackCode,
    occurredAt,
    route: safeRoute,
  };
}

async function bridgeEnvelope(route, options = {}) {
  try {
    return { __shuyingBridgeEnvelope: true, ok: true, payload: await bridgeFetch(route, options) };
  } catch (error) {
    return { __shuyingBridgeEnvelope: true, ok: false, error: serializeBridgeError(error, route) };
  }
}

ipcMain.handle("shuying:bridge-health", async () => bridgeEnvelope("/health"));
ipcMain.handle("shuying:douyin-browser-cancel", async () => {
  if (typeof activeDouyinVerificationCancel !== "function") return { cancelled: false };
  activeDouyinVerificationCancel();
  return { cancelled: true };
});
ipcMain.handle(MAGINE_CANVAS_READY_CHANNEL, async () => waitForMagineCanvasReady());

for (const name of ["info", "save-settings", "check", "prepare-download", "open-download", "apply-prepared"]) {
  ipcMain.handle("shuying:update-" + name, async () => ({
    enabled: false, autoCheck: false, endpoint: "", currentVersion: app.getVersion(),
    message: UPDATE_INSTALL_DISABLED_MESSAGE,
  }));
}
ipcMain.handle("shuying:bridge-request", async (_event, input) => {
  const route = String(input && input.route ? input.route : "/health");
  if (!route.startsWith("/") || route.includes("://") || route.startsWith("/_internal/")) {
    return {
      __shuyingBridgeEnvelope: true,
      ok: false,
      error: { message: "Invalid bridge route.", statusCode: 0, payload: null },
    };
  }
  const method = String(input.method || "GET").toUpperCase();
  let body = input && input.body;
  if (!isClientSmoke && route === "/tasks" && method === "POST" && body && typeof body === "object") {
    const feature = String(body.feature || "").toLowerCase();
    const kind = String(body.kind || "").toLowerCase();
    if (feature === "video_extract" || kind === "video_extract") {
      const text = [
        ...(Array.isArray(body.urls) ? body.urls : []),
        body.url,
        body.text,
      ].map(value => String(value || "")).join("\n");
      const target = text.match(/https?:\/\/[^\s，,、；;）)〗\]"'》]+/i)?.[0] || "";
      if (target && isDouyinGuestUrl(target)) {
        // The browser session is used only to complete the public visitor
        // page and expose its media URL.  The downloader owns file storage;
        // this avoids Electron's downloadURL blocking the media request.
        // Start the local bridge while the browser is preparing.  The two
        // stages are independent; waiting for bridge readiness after capture
        // used to add its full startup time to every short-link task.
        const bridgeReadyPromise = startBridge();
        // Fast path: probe the public share page + App playback CDN through
        // the local Python bridge first (~0.9s, or 0ms if pre-warmed, with no
        // Chromium process).  Only fall back to headless browser capture when
        // the bridge confirms Douyin actually requires browser verification.
        let needsBrowserVerification = false;
        let preflightCancelled = false;
        const cancelPreflight = () => { preflightCancelled = true; };
        activeDouyinVerificationCancel = cancelPreflight;
        try {
          await bridgeReadyPromise;
          if (preflightCancelled) throw new Error("抖音安全验证已取消，本次任务未创建。");
          const preflight = await bridgeFetch("/video-extract/preflight", {
            method: "POST",
            body: JSON.stringify({ url: target, quality: body.quality || body.resolution || "" }),
            timeoutMs: 12000,
          });
          if (preflightCancelled) throw new Error("抖音安全验证已取消，本次任务未创建。");
          needsBrowserVerification = Boolean(
            preflight
            && preflight.directReady !== true
            && preflight.needsBrowserVerification === true,
          );
        } catch (preflightError) {
          if (preflightCancelled || /抖音安全验证已取消/.test(String(preflightError?.message || preflightError))) {
            emitDouyinBrowserStatus("failed", "抖音安全验证已取消，本次任务未创建。", { phase: "failed" });
            throw preflightError;
          }
          // Never stall on a cold Chromium launch just because local startup
          // contended with preflight; run_video_extract_task retries directly.
          needsBrowserVerification = false;
        } finally {
          if (activeDouyinVerificationCancel === cancelPreflight) activeDouyinVerificationCancel = null;
        }
        if (needsBrowserVerification) {
          let anonymousContext;
          try {
            anonymousContext = await captureDouyinAnonymousContext(target, input.timeoutMs);
            await bridgeReadyPromise;
          } catch (error) {
            try { await bridgeReadyPromise; } catch (_bridgeError) { /* Preserve the first confirmed failure. */ }
            throw error;
          }
          body = { ...body, _shuyingDouyinGuestContext: anonymousContext };
        }
      }
    }
  }
  return bridgeEnvelope(route, {
    method,
    body: body ? JSON.stringify(body) : undefined,
    timeoutMs: Object.prototype.hasOwnProperty.call(input, "timeoutMs") ? Number(input.timeoutMs) : undefined,
  });
});

ipcMain.handle("shuying:bridge-request-stream", async (event, input = {}) => {
  const route = String(input && input.route ? input.route : "/health");
  if (!route.startsWith("/") || route.includes("://")) {
    return { ok: false, error: { message: "Invalid bridge route.", statusCode: 0, payload: null } };
  }
  const suppliedStreamId = String(input.streamId || "").trim();
  const streamId = /^[a-z0-9-]{12,120}$/i.test(suppliedStreamId)
    ? suppliedStreamId
    : `bridge-stream-${Date.now().toString(36)}-${crypto.randomBytes(6).toString("hex")}`;
  const sendEvent = payload => {
    if (!event.sender || event.sender.isDestroyed()) return;
    event.sender.send("shuying:bridge-stream-event", { streamId, payload });
  };
  void bridgeStream(route, {
    method: String(input.method || "GET").toUpperCase(),
    body: input.body ? JSON.stringify(input.body) : undefined,
    timeoutMs: Object.prototype.hasOwnProperty.call(input, "timeoutMs") ? Number(input.timeoutMs) : undefined,
    onEvent: sendEvent,
  }).then(lastEvent => {
    const type = String(lastEvent && lastEvent.type ? lastEvent.type : "");
    if (!["complete", "cancelled", "error"].includes(type)) {
      sendEvent({ type: "error", error: "Bridge 流连接意外结束，未收到完成结果。" });
    }
  }).catch(error => {
    const detail = serializeBridgeError(error, route);
    sendEvent({
      type: "error",
      error: detail.message,
      statusCode: detail.statusCode,
      code: detail.code,
      payload: detail.payload,
      feedbackCode: detail.feedbackCode,
      occurredAt: detail.occurredAt,
      route: detail.route,
    });
  });
  return { ok: true, streamId };
});

ipcMain.handle("shuying:select-files", async (_event, options = {}) => {
  if (isClientSmoke && clientSmokeFileSelectionQueue.length) {
    return [clientSmokeFileSelectionQueue.shift()];
  }
  const result = await dialog.showOpenDialog(mainWindow, {
    properties: ["openFile", "multiSelections"],
    filters: options.filters || [
      { name: "Video", extensions: ["mp4", "mov", "mkv", "avi", "flv", "wmv"] },
      { name: "Text", extensions: ["txt", "srt", "ass", "json"] },
      { name: "All Files", extensions: ["*"] },
    ],
  });
  return result.canceled ? [] : result.filePaths;
});

ipcMain.handle("shuying:select-folder", async () => {
  const result = await dialog.showOpenDialog(mainWindow, {
    properties: ["openDirectory", "createDirectory"],
  });
  return result.canceled ? "" : result.filePaths[0];
});

ipcMain.handle("shuying:select-export-folder", async (_event, options = {}) => {
  if (isClientSmoke) {
    const smokeDir = path.join(app.getPath("userData"), "smoke-exports");
    await fs.promises.mkdir(smokeDir, { recursive: true });
    exportLocationStore.rememberDirectory(smokeDir);
    return smokeDir;
  }
  const result = await dialog.showOpenDialog(mainWindow, {
    title: String(options.title || "选择导出位置"),
    defaultPath: exportLocationStore.defaultDirectory(),
    properties: ["openDirectory", "createDirectory"],
  });
  if (result.canceled || !result.filePaths[0]) return "";
  const selected = path.resolve(result.filePaths[0]);
  exportLocationStore.rememberDirectory(selected);
  return selected;
});

ipcMain.handle("shuying:get-export-directory", async (_event, options = {}) => (
  options && options.preferDesktop
    ? exportLocationStore.desktopDirectory()
    : exportLocationStore.defaultDirectory()
));

ipcMain.handle("shuying:select-export-file", async (_event, options = {}) => {
  const defaultName = String(options.defaultName || "述影导出").replace(/[<>:"/\\|?*\x00-\x1F]/g, "_").slice(0, 120) || "述影导出";
  if (isClientSmoke) {
    const smokeDir = path.join(app.getPath("userData"), "smoke-exports");
    await fs.promises.mkdir(smokeDir, { recursive: true });
    return { canceled: false, path: path.join(smokeDir, defaultName) };
  }
  const result = await dialog.showSaveDialog(mainWindow, {
    title: String(options.title || "保存导出文件"),
    defaultPath: exportLocationStore.defaultFilePath(defaultName),
    filters: Array.isArray(options.filters) && options.filters.length
      ? options.filters
      : [{ name: "All Files", extensions: ["*"] }],
    properties: ["createDirectory", "showOverwriteConfirmation"],
  });
  return result.canceled || !result.filePath
    ? { canceled: true, path: "" }
    : { canceled: false, path: path.resolve(result.filePath) };
});

ipcMain.handle("shuying:remember-export-path", async (_event, targetPath, options = {}) => ({
  ok: exportLocationStore.rememberPath(String(targetPath || ""), {
    isDirectory: Boolean(options && options.isDirectory),
  }),
}));

ipcMain.handle("shuying:read-clipboard-text", async () => clipboard.readText() || "");
ipcMain.handle("shuying:write-clipboard-text", async (_event, text) => {
  clipboard.writeText(String(text ?? ""));
  return true;
});

ipcMain.handle("shuying:browser-overlay-update", async (event, payload = {}) => {
  assertTrustedRendererEvent(event);
  return updateBrowserOverlay(payload);
});

ipcMain.handle("shuying:browser-overlay-hide", async (event, nodeId) => {
  assertTrustedRendererEvent(event);
  return hideBrowserOverlay(nodeId);
});

ipcMain.handle("shuying:browser-overlay-hide-all", async (event) => {
  assertTrustedRendererEvent(event);
  return hideAllBrowserOverlays();
});

ipcMain.handle("shuying:browser-overlay-command", async (event, payload = {}) => {
  assertTrustedRendererEvent(event);
  return runBrowserOverlayCommand(payload);
});

ipcMain.handle("shuying:read-text-file", (_event, targetPath, options) => readTextFile(targetPath, options));

ipcMain.handle("shuying:save-text-file", async (_event, options = {}) => {
  const content = String(options && options.content !== undefined ? options.content : "");
  const defaultName = String(options.defaultName || "述影导出.txt").replace(/[<>:"/\\|?*\x00-\x1F]/g, "_").slice(0, 120) || "述影导出.txt";
  const requestedName = options.defaultPath
    ? path.basename(path.resolve(String(options.defaultPath)))
    : defaultName;
  const defaultPath = exportLocationStore.defaultFilePath(requestedName);
  if (isClientSmoke) {
    const smokeDir = path.join(app.getPath("userData"), "smoke-exports");
    const smokePath = path.join(smokeDir, path.basename(defaultPath) || defaultName);
    await fs.promises.mkdir(smokeDir, { recursive: true });
    await fs.promises.writeFile(smokePath, content, "utf8");
    exportLocationStore.rememberPath(smokePath);
    return { canceled: false, path: smokePath, size: Buffer.byteLength(content, "utf8") };
  }
  const result = await dialog.showSaveDialog(mainWindow, {
    title: String(options.title || "保存导出文件"),
    defaultPath,
    filters: Array.isArray(options.filters) && options.filters.length
      ? options.filters
      : [
        { name: "Text", extensions: ["txt"] },
        { name: "All Files", extensions: ["*"] },
      ],
    properties: ["createDirectory", "showOverwriteConfirmation"],
  });
  if (result.canceled || !result.filePath) return { canceled: true, path: "" };
  const resolved = path.resolve(result.filePath);
  await fs.promises.mkdir(path.dirname(resolved), { recursive: true });
  await fs.promises.writeFile(resolved, content, "utf8");
  exportLocationStore.rememberPath(resolved);
  return { canceled: false, path: resolved, size: Buffer.byteLength(content, "utf8") };
});

ipcMain.handle("shuying:save-local-file", async (_event, options = {}) => {
  const requestedSourcePath = String(options.sourcePath || "").trim();
  if (!requestedSourcePath || !path.isAbsolute(requestedSourcePath) || requestedSourcePath.includes("\0")) {
    throw new Error("图片源文件路径无效，无法下载。");
  }
  const sourcePath = path.resolve(requestedSourcePath);
  const sourceStat = await fs.promises.stat(sourcePath).catch(() => null);
  if (!sourceStat?.isFile()) throw new Error("图片源文件不存在，无法下载。");
  const sourceName = path.basename(sourcePath);
  const sourceExtension = path.extname(sourceName).toLowerCase();
  if (![".png", ".jpg", ".jpeg", ".webp"].includes(sourceExtension)) {
    throw new Error("当前结果不是受支持的图片文件。");
  }
  const fallbackName = String(options.defaultName || sourceName)
    .replace(/[<>:"/\\|?*\x00-\x1F]/g, "_")
    .slice(0, 120) || sourceName;
  const defaultName = path.extname(fallbackName) ? fallbackName : `${fallbackName}${sourceExtension}`;
  if (isClientSmoke) {
    const smokeDir = path.join(app.getPath("userData"), "smoke-exports");
    await fs.promises.mkdir(smokeDir, { recursive: true });
    const smokePath = path.join(smokeDir, defaultName);
    await fs.promises.copyFile(sourcePath, smokePath);
    exportLocationStore.rememberPath(smokePath);
    return { canceled: false, path: smokePath, size: sourceStat.size };
  }
  const result = await dialog.showSaveDialog(mainWindow, {
    title: String(options.title || "下载生成图片"),
    defaultPath: exportLocationStore.defaultFilePath(defaultName),
    filters: [{ name: "图片文件", extensions: [sourceExtension.slice(1)] }],
    properties: ["createDirectory", "showOverwriteConfirmation"],
  });
  if (result.canceled || !result.filePath) return { canceled: true, path: "" };
  const resolved = path.resolve(result.filePath);
  if (path.extname(resolved).toLowerCase() !== sourceExtension) {
    throw new Error(`请使用 ${sourceExtension.slice(1).toUpperCase()} 文件扩展名保存图片。`);
  }
  await fs.promises.mkdir(path.dirname(resolved), { recursive: true });
  await fs.promises.copyFile(sourcePath, resolved);
  exportLocationStore.rememberPath(resolved);
  return { canceled: false, path: resolved, size: sourceStat.size };
});

ipcMain.handle("shuying:open-path", async (_event, targetPath) => {
  if (!targetPath || typeof targetPath !== "string") return false;
  const result = await shell.openPath(targetPath);
  return result === "";
});

ipcMain.handle("shuying:open-external", async (_event, url) => openExternalUrl(url));

ipcMain.handle("shuying:window-control", async (_event, command) => {
  const win = BrowserWindow.getFocusedWindow() || mainWindow;
  if (!win) return { ok: false };
  if (command === "minimize") win.minimize();
  if (command === "maximize") {
    if (win.isMaximized()) win.unmaximize();
    else win.maximize();
  }
  if (command === "close") win.close();
  return { ok: true, maximized: win.isMaximized() };
});

app.whenReady().then(() => {
  recordStartupMilestone("electronReady", { packaged: app.isPackaged });
  Menu.setApplicationMenu(null);
  createWindow();
  startBridge()
    .then(() => {
      recordStartupMilestone("bridgeReady");
    })
    .catch(error => {
      appendBridgeLog(`[${new Date().toISOString()}] bridge startup failed: ${error.message}\n`);
    })
    .finally(() => {
      // The home renderer and Bridge are the critical startup path. The
      // embedded canvas is prebuilt in production and starts only after that
      // path settles so its process cannot compete with first interaction.
      void startMagineCanvasServer().then(finishStartupTimingProbe);
    });
  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on("before-quit", event => {
  stopMagineCanvasServer();
  if (bridgeShutdownComplete || !bridgeIsRunning()) return;
  event.preventDefault();
  void stopBridgeForQuit().finally(() => app.quit());
});

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") app.quit();
});
