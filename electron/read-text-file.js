const fs = require("node:fs");
const path = require("node:path");

// Shared by the main-process IPC handler and the isolated Electron checks.
async function readTextFile(targetPath, options = {}) {
  if (!targetPath || typeof targetPath !== "string") {
    throw new Error("Text file path is required.");
  }
  const resolved = path.resolve(targetPath);
  const extension = path.extname(resolved).toLowerCase();
  if (![".txt", ".srt", ".ass", ".md", ".json"].includes(extension)) {
    throw new Error("只支持读取 TXT、SRT、ASS、Markdown 文本或 JSON 项目文件。");
  }
  const stat = await fs.promises.stat(resolved);
  if (!stat.isFile()) throw new Error("选择的路径不是文件。");
  const ceiling = (extension === ".json" ? 8 : 2) * 1024 * 1024;
  const requested = Number(options.maxBytes ?? 1024 * 1024);
  if (!Number.isFinite(requested) || requested <= 0) throw new Error("文件大小限制无效。");
  const maxBytes = Math.max(4096, Math.min(requested, ceiling));
  if (stat.size > maxBytes) {
    throw new Error(`文件过大，请选择 ${Math.round(maxBytes / 1024)}KB 以内的文本。`);
  }
  const text = await fs.promises.readFile(resolved, "utf8");
  return { path: resolved, name: path.basename(resolved), size: stat.size, text };
}

module.exports = { readTextFile };
