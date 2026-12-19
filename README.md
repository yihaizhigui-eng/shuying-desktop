# 述影 AI 桌面版

本地视频创作工作台。用 Electron 管理素材、字幕、文案、音频和自动剪辑，用 Python 处理媒体。附中文开发说明和多项目拉取工具。

**分类**　视频创作　·　公开源码　·　主分支 `main`

[工程问题库](docs/engineering-history/README.md) · [按组件找问题](docs/engineering-history/by-component.md) · [更新说明](更新说明.md)

## 获取代码

在准备存放项目的目录打开 PowerShell。已安装 Git 就能克隆。只想读源码，可在仓库首页点 Code → Download ZIP。

```powershell
git clone https://github.com/yihaizhigui-eng/shuying-desktop.git
cd shuying-desktop
```

## 启动桌面工作台

推荐 Windows 10 或 11、Node.js 22 或 24、npm、Python 3.11 和 Git。需要视频处理时先把 FFmpeg 和 ffprobe 加到 PATH。第一次安装要从 npm 下载 Electron。请在可写的源码目录里打开 PowerShell，执行以下命令。

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/python/requirements.txt
npm ci
npm start
```

窗口直接进入创作工作区。先打开 **设置 → 运行诊断**。素材库初次为空，可以导入有权使用的文件。修改前端或 Python 后，关闭窗口重新运行 `npm start`。使用其他 Python 环境时，可先指定解释器。

```powershell
$env:SHUYING_PYTHON = (Get-Command python).Source
npm start
```

## 接入自己的模型

进入 **设置 → AI 服务**，依次填写兼容 OpenAI 的基础地址、文本模型标识、服务令牌。点 **保存设置** 将配置写到本机。点击 **检测模型** 会请求模型列表，并可能发出一条试生成请求，服务商可能按量计费。

- 地址格式如 `https://example.invalid/v1`，请替换成实际服务地址。不要把密钥写进地址，也不要在末尾追加 `/chat/completions`。本机测试可以用 `http://127.0.0.1:端口/v1`。
- 换地址要重新填写对应令牌。连接测试覆盖 `GET /models` 和 `POST /chat/completions`。只提供其中一个接口的服务可能无法通过完整测试。
- 对话、图像识别、长视频理解和多模态剪辑对接口能力的要求不同。文本请求成功后，请按具体功能确认服务商支持的模型、输入格式和上下文长度。调用外部服务前确认允许上传所选素材。
- 客户端不要求原平台账号。开源仓库不提供在线账号、配额、历史任务、个人参考稿、受限制的提示词资源、模型权重或商业服务。只需开发界面与本机工作区时可以不配置模型。

## 常见开发任务

| 要调整的地方 | 先看这些文件 |
| --- | --- |
| 导航、模型设置与页面状态 | `ui/index.html`、`ui/app.js`、`ui/styles.css` |
| 自动剪辑时间线与交互 | `ui/auto-edit.js`、`ui/auto-edit-service.js`、`ui/auto-edit.css` |
| 桌面窗口、文件选择和进程通信 | `electron/main.js`、`electron/preload.js` |
| 启动 Python、管理端口与请求 | `electron/bridge-process.js`、`backend/python/shuying_pc_bridge.py` |
| 自定义服务与模型配置 | `backend/python/shuying_app/services/ai_settings.py`、`ai_runtime_presets.py` |
| 字幕、视频识别、剪辑与转码 | `backend/python/shuying_app/features` 下的 `subtitle_ocr`、`video_copywriting`、`auto_edit`、`video_transcode` |

例如要添加一个设置项，先在 `ui/app.js` 的 `settingsApiPanel` 加输入框，再把字段接入 `settingsPayloadFromState` 和 `applyBridgeSettings`。Python 端补上校验、持久化和读取逻辑。私密值只回传“是否已设置”，避免将明文传回界面或写入日志。

### 可选的媒体能力

- 转码与抽帧需要 FFmpeg、ffprobe。可以在终端运行 `ffmpeg -version` 和 `ffprobe -version` 检查。剪映草稿导出依赖本机素材路径与兼容的剪映版本。
- 字幕 OCR、语音识别、声音克隆和视觉分析需要各自的模型与运行环境。按模块查看 [可选依赖清单](backend/python/可选依赖.md)。未安装时会影响对应功能，工作台仍可启动。缺少原有专用资源的流程需要开发者提供可用替代资源。
- 使用无限画布时，在另一目录先按 [述影漫界](https://github.com/yihaizhigui-eng/shuying-manjie-studio) 的说明启动 `npm run dev`，确保本机 3100 端口可用。在桌面版目录另开 PowerShell，执行以下两行。默认不开启画布联动。

```powershell
$env:SHUYING_ENABLE_CANVAS = "1"
npm start
```

### 验证一次改动

```powershell
npm run check
npm test
npm run test:local
.\.venv\Scripts\python.exe -m compileall -q backend/python
```

`npm test` 覆盖进程启停、任务流、窗口与启动顺序。`npm run test:local` 启动临时 Python 工作区和本机模拟模型服务，检查空库启动、设置保存、测试请求、令牌隔离。无需真实令牌或付费接口。使用自有模型测试时，先用一条不含个人信息的短文本确认结果。

### 文件与备份

模型配置在 `data/config`，工作数据、缓存、日志、模型和导出文件留在本机。Git 忽略这些目录。换电脑时请单独迁移自己需要的素材和本地工作数据，在新机器上重填令牌。代码更新请使用 Git。当前发布提供可编辑的源码，未随附安装包或自动更新服务器。

## 一次拉取六个开源项目

打开 [中文拉取工具](tools/workspace/README.md)。在本项目的 `tools/workspace` 中双击 `Start.cmd`，选择 2，再输入 `P` 拉取全部公开项目。也可以按编号只选一项。已有项目使用选项 3 更新。各项目有独立的依赖和开发说明。

自动剪辑的上游来源、修改和第三方许可证见 [上游说明](backend/python/shuying_app/features/auto_edit/UPSTREAM.md)、[许可证目录](backend/python/shuying_app/features/auto_edit/licenses) 与 [剪映草稿组件授权](backend/python/shuying_app/features/auto_edit/vendor/pyJianYingDraft/LICENSE)。

## 怎么继续开发

可以先在 GitHub 上点 **Fork** 建立自己的副本，再将下方拉取命令中的账号换成你的账号。向原项目提交修改时，从自己的分支发起 Pull Request。

```powershell
git switch main
git pull --ff-only
git switch -c dev/my-change
```

改完后运行上面的测试，确认实际修改，再提交本次需要的文件。下面用修改说明书举例，改代码时把文件名换成对应的源码路径。

```powershell
git status --short
git add -- README.md
git diff --cached
git commit -m "补充中文开发步骤"
git push -u origin HEAD
```

`git pull --ff-only` 只会在能直接前进时更新。遇到本地修改或分支分叉先保留自己的工作，避免覆盖。从 ZIP 下载的文件没有 Git 历史，长期开发建议一开始使用 git clone。

[六项目入口与批量拉取](https://github.com/yihaizhigui-eng/shuying-desktop/tree/main/tools/workspace) · [参与开发](CONTRIBUTING.md) · [更新说明](更新说明.md) · [安全说明](SECURITY.md)

## 使用许可

本项目自有代码按 [MIT 许可证](LICENSE) 开放。界面图标沿用 Lucide 的授权，详见 `ui/vendor/LICENSE`。独立工具、第三方模块和外部模型按各自的许可使用。
