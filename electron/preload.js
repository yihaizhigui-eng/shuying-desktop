const { contextBridge, ipcRenderer, webUtils } = require("electron");

async function unwrapBridgeEnvelope(promise) {
  const result = await promise;
  if (!result || result.__shuyingBridgeEnvelope !== true) return result;
  if (result.ok) return result.payload;
  const detail = result.error || {};
  throw {
    name: "BridgeError",
    message: detail.message || "Bridge request failed.",
    statusCode: detail.statusCode || 0,
    payload: detail.payload || null,
    code: detail.code || "",
    feedbackCode: detail.feedbackCode || "",
    occurredAt: detail.occurredAt || "",
    route: detail.route || "",
  };
}

function bridgeRequest(route, options = {}) {
  const input = {
    route,
    method: options.method || "GET",
    body: options.body || null,
  };
  if (Object.prototype.hasOwnProperty.call(options, "timeoutMs")) input.timeoutMs = Number(options.timeoutMs);
  return unwrapBridgeEnvelope(ipcRenderer.invoke("shuying:bridge-request", input));
}

function bridgeRequestStream(route, options = {}, onEvent) {
  if (typeof onEvent !== "function") return Promise.reject(new Error("Bridge stream callback is required."));
  const streamId = `renderer-stream-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
  return new Promise((resolve, reject) => {
    let settled = false;
    const cleanup = () => ipcRenderer.removeListener("shuying:bridge-stream-event", listener);
    const settle = (callback, value) => {
      if (settled) return;
      settled = true;
      cleanup();
      callback(value);
    };
    const listener = (_event, envelope = {}) => {
      if (String(envelope.streamId || "") !== streamId) return;
      const payload = envelope.payload && typeof envelope.payload === "object" ? envelope.payload : {};
      try {
        onEvent(payload);
      } catch {
        // Renderer callbacks must not leave the bridge stream open.
      }
      if (payload.type === "complete") {
        settle(resolve, payload.response || {});
      } else if (payload.type === "cancelled") {
        settle(resolve, payload.response || { cancelled: true, requestId: payload.requestId || "" });
      } else if (payload.type === "error") {
        const error = new Error(String(payload.error || "Bridge stream failed."));
        error.statusCode = Number(payload.statusCode || 0) || 0;
        error.code = String(payload.code || "");
        error.payload = payload.payload ?? null;
        error.feedbackCode = String(payload.feedbackCode || "");
        error.occurredAt = String(payload.occurredAt || "");
        error.route = String(payload.route || route || "");
        settle(reject, error);
      }
    };
    ipcRenderer.on("shuying:bridge-stream-event", listener);
    const input = {
      streamId,
      route,
      method: options.method || "GET",
      body: options.body || null,
    };
    if (Object.prototype.hasOwnProperty.call(options, "timeoutMs")) input.timeoutMs = Number(options.timeoutMs);
    ipcRenderer.invoke("shuying:bridge-request-stream", input).then(result => {
      if (result && result.ok) return;
      const detail = result && result.error ? result.error : {};
      const error = new Error(detail.message || "Bridge stream could not start.");
      error.statusCode = Number(detail.statusCode || 0) || 0;
      error.code = String(detail.code || "");
      error.payload = detail.payload ?? null;
      error.feedbackCode = String(detail.feedbackCode || "");
      error.occurredAt = String(detail.occurredAt || "");
      error.route = String(detail.route || route || "");
      settle(reject, error);
    }).catch(error => settle(reject, error));
  });
}

function magineCanvasReady() {
  return ipcRenderer.invoke("shuying:magine-canvas-ready");
}

function onMagineCanvasReady(callback) {
  if (typeof callback !== "function") return () => {};
  const listener = (_event, payload = {}) => callback(payload || {});
  ipcRenderer.on("shuying:magine-canvas-ready", listener);
  return () => ipcRenderer.removeListener("shuying:magine-canvas-ready", listener);
}

function onDouyinBrowserStatus(callback) {
  if (typeof callback !== "function") return () => {};
  const listener = (_event, payload = {}) => callback(payload || {});
  ipcRenderer.on("shuying:douyin-browser-status", listener);
  return () => ipcRenderer.removeListener("shuying:douyin-browser-status", listener);
}

function pathForDroppedFile(file) {
  try {
    return webUtils && typeof webUtils.getPathForFile === "function" ? webUtils.getPathForFile(file) : "";
  } catch (_error) {
    return "";
  }
}

function closestDropTargetDatasetValue(event, selector, key) {
  const candidates = [
    event?.target,
    Number.isFinite(event?.clientX) && Number.isFinite(event?.clientY)
      ? document.elementFromPoint(event.clientX, event.clientY)
      : null,
  ];
  for (const candidate of candidates) {
    const node = typeof candidate?.closest === "function" ? candidate.closest(selector) : null;
    const value = node?.dataset ? String(node.dataset[key] || "") : "";
    if (value) return value;
  }
  return "";
}

function dispatchDroppedFilePaths(event) {
  const files = Array.from(event?.dataTransfer?.files || []);
  if (!files.length) return;
  const payload = files
    .map(file => ({
      path: pathForDroppedFile(file),
      name: String(file?.name || ""),
      type: String(file?.type || ""),
    }))
    .filter(item => item.path || item.name);
  if (!payload.length) return;
  const target = {
    mergeDrop: closestDropTargetDatasetValue(event, "[data-merge-drop]", "mergeDrop"),
  };
  try {
    window.dispatchEvent(new CustomEvent("shuying:file-drop", {
      detail: JSON.stringify({ files: payload, target }),
    }));
  } catch (_error) {
    // The regular renderer drop handler can still try its own fallbacks.
  }
}

window.addEventListener("dragover", event => {
  if (!event?.dataTransfer?.files?.length) return;
  event.preventDefault();
  event.dataTransfer.dropEffect = "copy";
}, true);

window.addEventListener("drop", event => {
  if (!event?.dataTransfer?.files?.length) return;
  event.preventDefault();
  dispatchDroppedFilePaths(event);
}, true);

contextBridge.exposeInMainWorld("shuying", {
  platform: process.platform,
  magineCanvasUrl: "http://127.0.0.1:3100/?shuyingEmbed=1",
  magineCanvasReady,
  onMagineCanvasReady,
  onDouyinBrowserStatus,
  cancelDouyinBrowserVerification: () => ipcRenderer.invoke("shuying:douyin-browser-cancel"),
  bridgeHealth: () => unwrapBridgeEnvelope(ipcRenderer.invoke("shuying:bridge-health")),
  request: bridgeRequest,
  requestStream: bridgeRequestStream,
  createTask: body => bridgeRequest("/tasks", { method: "POST", body }),
  cancelTask: (taskId, options = {}) => bridgeRequest(`/tasks/${encodeURIComponent(taskId)}/cancel`, {
    method: "POST",
    body: options && typeof options === "object" ? options : {},
  }),
  listFeatures: () => bridgeRequest("/features"),
  windowControl: command => ipcRenderer.invoke("shuying:window-control", command),
  selectFiles: options => ipcRenderer.invoke("shuying:select-files", options || {}),
  selectFolder: () => ipcRenderer.invoke("shuying:select-folder"),
  selectExportFolder: options => ipcRenderer.invoke("shuying:select-export-folder", options || {}),
  selectExportFile: options => ipcRenderer.invoke("shuying:select-export-file", options || {}),
  getExportDirectory: options => ipcRenderer.invoke("shuying:get-export-directory", options || {}),
  rememberExportPath: (targetPath, options = {}) => ipcRenderer.invoke("shuying:remember-export-path", targetPath, options || {}),
  getPathForFile: file => {
    return pathForDroppedFile(file);
  },
  readClipboardText: () => ipcRenderer.invoke("shuying:read-clipboard-text"),
  writeClipboardText: text => ipcRenderer.invoke("shuying:write-clipboard-text", String(text ?? "")),
  readTextFile: (targetPath, options = {}) => ipcRenderer.invoke("shuying:read-text-file", targetPath, options || {}),
  saveTextFile: options => ipcRenderer.invoke("shuying:save-text-file", options || {}),
  saveLocalFile: options => ipcRenderer.invoke("shuying:save-local-file", options || {}),
  openPath: targetPath => ipcRenderer.invoke("shuying:open-path", targetPath),
  openExternal: url => ipcRenderer.invoke("shuying:open-external", url),
  browserOverlayUpdate: payload => ipcRenderer.invoke("shuying:browser-overlay-update", payload || {}),
  browserOverlayHide: nodeId => ipcRenderer.invoke("shuying:browser-overlay-hide", String(nodeId || "")),
  browserOverlayHideAll: () => ipcRenderer.invoke("shuying:browser-overlay-hide-all"),
  browserOverlayCommand: payload => ipcRenderer.invoke("shuying:browser-overlay-command", payload || {}),
  updateInfo: () => ipcRenderer.invoke("shuying:update-info"),
  saveUpdateSettings: settings => ipcRenderer.invoke("shuying:update-save-settings", settings || {}),
  checkForUpdates: settings => ipcRenderer.invoke("shuying:update-check", settings || {}),
  prepareUpdateDownload: update => ipcRenderer.invoke("shuying:update-prepare-download", update || {}),
  openUpdateDownload: update => ipcRenderer.invoke("shuying:update-open-download", update || {}),
  applyPreparedUpdate: update => ipcRenderer.invoke("shuying:update-apply-prepared", update || {}),
  onUpdateDownloadProgress: callback => {
    if (typeof callback !== "function") return () => {};
    const listener = (_event, payload) => callback(payload || {});
    ipcRenderer.on("shuying:update-download-progress", listener);
    return () => ipcRenderer.removeListener("shuying:update-download-progress", listener);
  },
});

contextBridge.exposeInMainWorld("magineDesktop", {
  isDesktop: false,
  openExternal: url => ipcRenderer.invoke("shuying:open-external", url),
  selectDirectory: () => ipcRenderer.invoke("shuying:select-folder"),
});
