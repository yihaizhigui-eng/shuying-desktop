const childProcess = require("child_process");
const fs = require("fs");
const os = require("os");
const path = require("path");

const ignoredDirectories = new Set([
  ".git",
  "node_modules",
  "dist",
  "build",
  "outputs",
  "work",
  "Default",
  "Crashpad",
  "Cache",
  "Code Cache",
  "GPUCache",
]);
const backendHiddenSkillNames = new Set(["ui-polish"]);

function codexHome() {
  return process.env.CODEX_HOME || path.join(os.homedir(), ".codex");
}

function normalizePath(value) {
  return path.resolve(value).replace(/[\\/]+$/, "");
}

function isDirectory(value) {
  try {
    return fs.statSync(value).isDirectory();
  } catch (_error) {
    return false;
  }
}

function ensureUserSkillDirectory() {
  const directory = path.join(codexHome(), "skills");
  fs.mkdirSync(directory, { recursive: true });
  return directory;
}

function configuredRoots() {
  const fromEnv = String(process.env.SHUYING_SKILL_ROOTS || "")
    .split(path.delimiter)
    .map(item => item.trim())
    .filter(Boolean);
  return uniqueExistingDirectories([
    ...fromEnv,
    path.join(codexHome(), "skills"),
    path.join(codexHome(), "plugins", "cache"),
  ]);
}

function projectRoot() {
  return path.resolve(__dirname, "..", "..");
}

function bridgeError(payload) {
  const error = new Error(payload?.message || "Skill bridge failed");
  error.statusCode = payload?.statusCode || (payload?.message?.includes("已经存在") ? 409 : 400);
  return error;
}

function runPythonSkillBridge(command, args = []) {
  const pythonCommands = [process.env.PYTHON, "python", "py"].filter(Boolean);
  for (const pythonCommand of pythonCommands) {
    const pythonArgs = pythonCommand === "py"
      ? ["-3", "-m", "shuying_app.services.skill_review_bridge", command, ...args]
      : ["-m", "shuying_app.services.skill_review_bridge", command, ...args];
    const result = childProcess.spawnSync(pythonCommand, pythonArgs, {
      cwd: projectRoot(),
      encoding: "utf8",
      env: {
        ...process.env,
        PYTHONIOENCODING: "utf-8",
      },
      windowsHide: true,
      maxBuffer: 1024 * 1024 * 4,
    });
    if (result.error) continue;
    const output = String(result.stdout || "").trim();
    if (!output) continue;
    try {
      return JSON.parse(output);
    } catch (_error) {
      continue;
    }
  }
  return null;
}

function uniqueExistingDirectories(values) {
  const seen = new Set();
  const result = [];
  values.forEach(value => {
    if (!value || !isDirectory(value)) return;
    const resolved = normalizePath(value);
    const key = resolved.toLowerCase();
    if (seen.has(key)) return;
    seen.add(key);
    result.push(resolved);
  });
  return result;
}

function findSkillFiles(root, maxDepth = 8) {
  const skillFiles = [];

  function walk(directory, depth) {
    if (depth > maxDepth) return;
    let entries = [];
    try {
      entries = fs.readdirSync(directory, { withFileTypes: true });
    } catch (_error) {
      return;
    }

    if (entries.some(entry => entry.isFile() && entry.name === "SKILL.md")) {
      skillFiles.push(path.join(directory, "SKILL.md"));
      return;
    }

    entries
      .filter(entry => entry.isDirectory())
      .forEach(entry => {
        if (ignoredDirectories.has(entry.name)) return;
        walk(path.join(directory, entry.name), depth + 1);
      });
  }

  walk(root, 0);
  return skillFiles;
}

function parseFrontmatter(markdown) {
  const match = markdown.match(/^---\s*\r?\n([\s\S]*?)\r?\n---\s*/);
  if (!match) return {};
  const data = {};
  match[1].split(/\r?\n/).forEach(line => {
    const item = line.match(/^([A-Za-z0-9_-]+):\s*(.*)$/);
    if (!item) return;
    data[item[1]] = item[2].replace(/^["']|["']$/g, "").trim();
  });
  return data;
}

function stripFrontmatter(markdown) {
  return markdown.replace(/^---\s*\r?\n[\s\S]*?\r?\n---\s*/, "").trim();
}

function firstHeading(markdown) {
  const match = stripFrontmatter(markdown).match(/^#\s+(.+)$/m);
  return match ? match[1].trim() : "";
}

function firstParagraph(markdown) {
  return stripFrontmatter(markdown)
    .split(/\r?\n\r?\n/)
    .map(block => block.replace(/^#+\s+/gm, "").replace(/[`*_>#-]/g, "").trim())
    .find(Boolean) || "";
}

function truncate(value, length) {
  const text = String(value || "").replace(/\s+/g, " ").trim();
  return text.length > length ? `${text.slice(0, length - 1)}…` : text;
}

function isBackendHiddenSkillSlug(value) {
  return backendHiddenSkillNames.has(String(value || "").trim().toLowerCase());
}

function countFiles(directory) {
  let total = 0;

  function walk(current) {
    let entries = [];
    try {
      entries = fs.readdirSync(current, { withFileTypes: true });
    } catch (_error) {
      return;
    }
    entries.forEach(entry => {
      if (entry.isDirectory()) {
        if (!ignoredDirectories.has(entry.name)) walk(path.join(current, entry.name));
        return;
      }
      if (entry.isFile()) total += 1;
    });
  }

  if (isDirectory(directory)) walk(directory);
  return total;
}

function assetSummary(skillDirectory) {
  const groups = ["references", "scripts", "assets"].map(name => {
    const directory = path.join(skillDirectory, name);
    return {
      name,
      count: countFiles(directory),
      exists: isDirectory(directory),
    };
  });
  const visible = groups.filter(item => item.exists);
  if (!visible.length) return "无附加资产目录";
  return visible.map(item => `${item.name} ${item.count}`).join(" · ");
}

function classifySkill(skillDirectory) {
  const resolved = normalizePath(skillDirectory).toLowerCase();
  const home = normalizePath(codexHome()).toLowerCase();
  const systemRoot = normalizePath(path.join(codexHome(), "skills", ".system")).toLowerCase();
  const pluginRoot = normalizePath(path.join(codexHome(), "plugins", "cache")).toLowerCase();
  const userRoot = normalizePath(path.join(codexHome(), "skills")).toLowerCase();

  if (resolved.startsWith(systemRoot)) return { label: "系统内置", type: "builtin" };
  if (resolved.startsWith(pluginRoot)) return { label: "插件内置", type: "builtin" };
  if (resolved.startsWith(userRoot) || resolved.startsWith(home)) return { label: "用户导入", type: "user" };
  return { label: "本机目录", type: "local" };
}

function inspectSkill(skillFile) {
  const skillDirectory = path.dirname(skillFile);
  const markdown = fs.readFileSync(skillFile, "utf8");
  const frontmatter = parseFrontmatter(markdown);
  const slug = frontmatter.name || path.basename(skillDirectory);
  const source = classifySkill(skillDirectory);
  const summary = assetSummary(skillDirectory);
  const title = firstHeading(markdown) || slug;
  const description = frontmatter.description || firstParagraph(markdown);
  const backendHidden = isBackendHiddenSkillSlug(slug);
  const readOnly = source.type === "builtin" || backendHidden;
  const assetTags = summary === "无附加资产目录" ? [] : summary.split(" · ").map(item => item.split(" ")[0]);

  return {
    id: normalizePath(skillDirectory),
    title: truncate(title, 48),
    slug: truncate(slug, 64),
    tags: [source.label, ...(readOnly ? ["只读"] : []), ...(backendHidden ? ["后台隐藏"] : []), ...assetTags].slice(0, 4),
    asset: readOnly && summary === "无附加资产目录" ? "只读保护" : summary,
    desc: truncate(description || "SKILL.md 暂未写入描述。", 220),
    reason: backendHidden
      ? "后台调度隐藏，仅在审查界面展示为只读资产。"
      : frontmatter.description
      ? "由 SKILL.md 描述和目录资产共同进入调度判断。"
      : "已读取 SKILL.md，等待补充 description 以提高自动调用判断精度。",
    path: skillDirectory,
    source: source.type,
    readOnly,
    backendHidden,
    active: /humanizer|shuying|skill-review/i.test(slug),
  };
}

function scanSkills() {
  const bridgePayload = runPythonSkillBridge("scan");
  if (bridgePayload?.ok) return bridgePayload;
  if (bridgePayload) throw bridgeError(bridgePayload);

  const validatorError = new Error("Skill 校验器不可用，已停止扫描。请先启动本机 Python 桥接服务后重试。");
  validatorError.statusCode = 503;
  throw validatorError;
}

function importSkillFolder(inputPath) {
  const bridgePayload = runPythonSkillBridge("import", [inputPath || ""]);
  if (bridgePayload?.ok) return bridgePayload;
  if (bridgePayload) throw bridgeError(bridgePayload);

  const validatorError = new Error("Skill 校验器不可用，已停止导入。请先启动本机 Python 桥接服务后重试。");
  validatorError.statusCode = 503;
  throw validatorError;
}

function openUserDirectory() {
  const bridgePayload = runPythonSkillBridge("open-dir");
  if (bridgePayload?.ok) return bridgePayload;

  const directory = ensureUserSkillDirectory();
  if (process.platform === "win32") {
    childProcess.spawn("explorer.exe", [directory], { detached: true, stdio: "ignore" }).unref();
  } else if (process.platform === "darwin") {
    childProcess.spawn("open", [directory], { detached: true, stdio: "ignore" }).unref();
  } else {
    childProcess.spawn("xdg-open", [directory], { detached: true, stdio: "ignore" }).unref();
  }
  return { ok: true, directory };
}

module.exports = {
  importSkillFolder,
  openUserDirectory,
  scanSkills,
};
