/* Auto-edit UI. Generation is enabled only when a real service is supplied.
 * Service contract and isolated UI acceptance data live in scripts/verify-auto-edit-ui.js.
 */
(function () {
  "use strict";
  const esc = value => String(value ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const copy = value => JSON.parse(JSON.stringify(value));
  const shotDuration = shot => shot.duration ?? (shot.out - shot.in);
  const shotRate = shot => (shot.out - shot.in) / shotDuration(shot);
  // Keep the editor timeline on the same display projection used by MP4 and
  // Jianying. The audio cue times remain untouched; only a tiny silence caused
  // by frame quantisation is covered by the preceding visible cue. Original
  // footage is a hard subtitle-stream boundary because its own in-picture
  // dialogue belongs to the source video.
  function displayCaptions(blocks, fps = 30) {
    const limit = 2 / (Number(fps) || 30);
    const result = [];
    let previousBlock = null;
    for (let blockIndex = 0; blockIndex < blocks.length; blockIndex += 1) {
      const block = blocks[blockIndex];
      if (block.kind !== "narration" || !Array.isArray(block.captions) || block.needsRedub) {
        previousBlock = block;
        continue;
      }
      const cues = block.captions.map((cue, index) => ({
        ...cue, blockIndex,
        start: Number(block.start) + Number(cue.start),
        end: Number(block.start) + Number(index + 1 < block.captions.length ? Math.max(cue.end, block.captions[index + 1].start) : cue.end),
      }));
      const boundaryGap = previousBlock ? Number(block.start) - Number(previousBlock.end) : null;
      if (previousBlock?.kind === "narration" && boundaryGap >= -1e-6 && boundaryGap <= limit + 1e-6 && cues.length && result.length && cues[0].start > result[result.length - 1].end) {
        result[result.length - 1].end = cues[0].start;
      }
      result.push(...cues);
      previousBlock = block;
    }
    return result;
  }
  function captionAt(block, seconds) {
    if (!block || block.kind !== "narration" || block.needsRedub || !Array.isArray(block.captions)) return "";
    const relative = Number(seconds) - Number(block.start);
    const cue = block.captions.find(item => relative >= Number(item.start) - 1e-3 && relative <= Number(item.end) + 1e-3);
    return cue?.text ? String(cue.text) : "";
  }
  const uid = () => crypto.randomUUID();
  const nameOf = path => String(path).split(/[\\/]/).pop();
  const time = seconds => `${Math.floor(Math.max(0, seconds) / 60).toString().padStart(2, "0")}:${(Math.max(0, seconds) % 60).toFixed(1).padStart(4, "0")}`;
  const icon = name => `<i data-lucide="${name}" aria-hidden="true"></i>`;
  const button = (action, label, symbol, cls = "", attrs = "") => `<button type="button" class="btn ${cls}" data-ae="${action}" ${attrs}>${symbol ? icon(symbol) : ""}${label}</button>`;
  function evidenceObservationView(scene) {
    const observation = scene?.structuredObservation;
    if (observation && typeof observation === "object") {
      const labels = { observed: "已观察", approximate: "近似观察", uncertain: "未确认" };
      const certainty = labels[observation.certainty] || "未确认";
      const rows = [];
      const add = (label, value) => { if (typeof value === "string" && value.trim()) rows.push(`<div><dt>${label}</dt><dd>${esc(value)}</dd></div>`); };
      add("观察", observation.observation);
      add("起始状态", observation.stateBefore);
      add("结束状态", observation.stateAfter);
      add("可见变化", observation.change);
      add("限制", observation.uncertainty);
      return `<div class="ae-observation-status ${observation.certainty === "approximate" ? "approximate" : observation.certainty === "observed" ? "observed" : "uncertain"}"><b>动作判断：${certainty}</b><span>只按下方结构化观察使用</span></div><dl class="ae-evidence-meta">${rows.join("") || "<div><dt>观察</dt><dd>未记录可核对的动作变化。</dd></div>"}</dl>`;
    }
    if (typeof scene?.action === "string" && scene.action.trim()) return `<div class="ae-observation-legacy"><b>旧格式，动作未确认</b><span>${esc(scene.action)}</span></div>`;
    return `<div class="ae-observation-legacy"><b>未记录结构化动作观察</b><span>动作不能从当前证据确认。</span></div>`;
  }
  function evidenceObservationLabel(scene) {
    const observation = scene?.structuredObservation;
    if (observation && typeof observation === "object") {
      const labels = { observed: ["已观察", "observed"], approximate: ["近似观察", "approximate"], uncertain: ["未确认", "uncertain"] };
      const [label, className] = labels[observation.certainty] || labels.uncertain;
      return `<span class="ae-evidence-certainty ${className}">动作：${label}</span>`;
    }
    if (typeof scene?.action === "string" && scene.action.trim()) return `<span class="ae-evidence-certainty legacy">动作：旧格式未确认</span>`;
    return `<span class="ae-evidence-certainty uncertain">动作：未确认</span>`;
  }
  const mediaUrl = path => {
    if (!path) return "";
    if (/^(blob:|file:\/\/\/|https?:\/\/(127\.0\.0\.1|localhost)(:|\/))/i.test(path)) return path;
    if (/^[a-z]:[\\/]/i.test(path)) return `file:///${path.replace(/\\/g, "/").split("/").map(encodeURIComponent).join("/").replace(/^([a-z])%3A/i, "$1:")}`;
    return "";
  };
  function validatePlan(plan) {
    if (!plan || plan.schemaVersion !== 1 || !Array.isArray(plan.sources) || !Array.isArray(plan.blocks) || !plan.blocks.length) throw new Error("这个文件不是有效的述影剪辑项目。请打开已保存的剪辑项目文件。");
    const openingOriginal = plan.output?.openingOriginal || "auto";
    if (!["auto", "before-first"].includes(openingOriginal)) throw new Error("项目的开头原声设置无效。");
    if (openingOriginal === "before-first" && plan.blocks[0]?.kind !== "original") throw new Error("项目标记为保留开头原声，但第一段不是原声片段。");
    const ids = new Set();
    for (const source of plan.sources) {
      if (!source.id || ids.has(source.id) || !source.path || !source.name) throw new Error("项目的原片信息不完整或重复。");
      ids.add(source.id);
    }
    const blockIds = new Set();
    for (const block of plan.blocks) {
      if (!block.id || blockIds.has(block.id) || !["narration", "original"].includes(block.kind) || typeof block.text !== "string" || !Number.isFinite(block.start) || !Number.isFinite(block.end) || block.start < 0 || block.end <= block.start || !Array.isArray(block.shots)) throw new Error("项目中的解说段或时间信息不完整。");
      if (block.audioMix !== undefined && (!block.audioMix || typeof block.audioMix !== "object" || typeof block.audioMix.volume !== "number" || !Number.isFinite(block.audioMix.volume) || block.audioMix.volume < 0 || block.audioMix.volume > 2 || (block.audioMix.muted !== undefined && typeof block.audioMix.muted !== "boolean"))) throw new Error("项目中的段落音量设置无效，请重新调整。");
      blockIds.add(block.id);
      for (const shot of block.shots) {
        if (!shot.id || !ids.has(shot.sourceId) || !Number.isFinite(shot.in) || !Number.isFinite(shot.out) || shot.in < 0 || shot.out <= shot.in) throw new Error("项目包含无法定位的镜头，请检查原片和起止时间。");
        if (!['cut', 'dissolve'].includes(shot.transitionIn || 'cut')) throw new Error("项目包含无法识别的转场方式，请重新选择。");
        if (!Number.isFinite(shotDuration(shot)) || shotDuration(shot) <= 0 || shotRate(shot) < .85 - 1e-6 || shotRate(shot) > 1.15 + 1e-6 || (block.kind === "original" && Math.abs(shotRate(shot) - 1) > 1e-6)) throw new Error("镜头播放速度无效，原声片段应保留原速。");
      }
    }
    return copy(plan);
  }

  function dissolveAllowed(currentPlan, blockIndex, shotIndex, nextShot) {
    const block = currentPlan?.blocks?.[blockIndex];
    if (!block || block.kind !== "narration" || !block.editingSkills?.skills?.includes("scene-transition")) return false;
    const flattened = currentPlan.blocks.flatMap((item, index) => item.shots.map((shot, position) => ({ block: item, blockIndex: index, shot, shotIndex: position })));
    const currentIndex = flattened.findIndex(item => item.blockIndex === blockIndex && item.shotIndex === shotIndex);
    if (currentIndex <= 0) return false;
    const previous = flattened[currentIndex - 1];
    if (!previous || previous.block.kind !== "narration" || previous.shot?.continuityId && previous.shot.continuityId === nextShot?.continuityId) return false;
    const fps = Number(currentPlan.output?.fps) || 30;
    const halfTransitionFrames = Math.max(1, Math.round(.2 * fps / 2));
    return Math.round(shotDuration(previous.shot) * fps) > halfTransitionFrames
      && Math.round(shotDuration(nextShot) * fps) > halfTransitionFrames;
  }

  window.createAutoEditWorkspace = function ({ bridge = window.shuying, service = null } = {}) {
    const root = document.createElement("section");
    root.className = "ae-workspace";
    root.setAttribute("aria-label", "自动剪辑工作台");
    const form = { title: "未命名剪辑", script: "", videos: [], voiceMode: "library", engine: "indextts1", voiceId: "", audio: null, originalMode: "highlight", openingOriginal: "auto", ratio: 15, model: "gemini-4-argon", analysisModel: "gemini-4-argon", planningModel: "gemini-4-argon", captionPreset: "standard", captionStyle: "standard", captionAnimation: "none", analysisPreferences: { language: "auto", sceneMode: "story", storyboardMode: "cinematic", assistWords: "" } };
    let screen = "input", plan = null, selected = 0, shotIndex = 0, voices = [], voiceState = "idle", voiceError = "";
    const batchBlocks = new Set();
    let job = null, error = "", message = "", dialog = "", history = [], redoHistory = [], dirty = false, inputsDirty = false, disposed = false, exportResult = null;
    let shelfTab = "script", inspectorTab = "shots", previewSourceId = "", timelineZoom = 100, selectionKind = "video";
    const layout = { left: 280, right: 280, timeline: null, hideLeft: false, hideRight: false };
    let recentJobs = [];
    let pendingSeek = null;
    let shuttleDirection = "";
    let shuttleSpeed = 1;
    let shuttleTimer = null;
    const textDrafts = new Map();
    let returnFocus = "";
    const blobUrls = new Set();
    let audioMixSnapshotBlock = "";
    const busy = () => Boolean(job && ["running", "stopping"].includes(job.state));
    const activeBlock = () => plan?.blocks[selected];
    const issues = () => {
      if (!plan) return [];
      const result = [];
      plan.blocks.forEach((b, i) => {
        if (b.needsTiming) result.push({ index: i, text: `第 ${i + 1} 段需要应用新的配音时长` });
        if (!b.shots.length) result.push({ index: i, text: `第 ${i + 1} 段缺少镜头` });
        const duration = b.shots.reduce((sum, s) => sum + shotDuration(s), 0);
        if (b.shots.length && Math.abs(duration - (b.end - b.start)) > 0.15) result.push({ index: i, text: `第 ${i + 1} 段镜头时长与声音不一致` });
        if (b.kind === "original" && b.shots.length !== 1) result.push({ index: i, text: `第 ${i + 1} 段原声应保留一个连续片段` });
        if (i && Math.abs(b.start - plan.blocks[i - 1].end) > 0.15) result.push({ index: i, text: `第 ${i + 1} 段与前段时间不连续` });
      });
      return result;
    };
    const serviceReady = action => typeof service?.[action] === "function";
    const inputErrors = () => [!form.script.trim() && "请填写或导入最终稿", !form.videos.length && "请添加至少一个原片", form.voiceMode === "library" && !voices.some(v => v.id === form.voiceId) && "请选择已保存的声音", form.voiceMode === "audio" && !form.audio && "请导入配音音频"].filter(Boolean);
    function note(text, failed = false) { error = failed ? text : ""; message = failed ? "" : text; render(); }
    function stateSnapshot(label) {
      return { id: uid(), label, at: new Date().toLocaleTimeString("zh-CN", { hour12: false }), plan: copy(plan), form: copy(form), inputsDirty };
    }
    function snapshot(label) {
      if (!plan) return;
      history.unshift(stateSnapshot(label));
      history = history.slice(0, 20);
      redoHistory = [];
    }
    function applySnapshot(entry) {
      plan = copy(entry.plan);
      Object.keys(form).forEach(key => { if (Object.hasOwn(entry.form, key)) form[key] = copy(entry.form[key]); });
      inputsDirty = Boolean(entry.inputsDirty);
      textDrafts.clear(); batchBlocks.clear(); previewSourceId = ""; pendingSeek = null;
      selected = Math.max(0, Math.min(selected, plan.blocks.length - 1));
      shotIndex = Math.max(0, Math.min(shotIndex, (plan.blocks[selected]?.shots?.length || 1) - 1));
      exportResult = null; dirty = true; dialog = "";
    }
    function undo() {
      if (!plan || !history.length) return note("没有可撤销的编辑。", true);
      redoHistory.unshift(stateSnapshot("重做前"));
      applySnapshot(history.shift());
      note("已撤销上一步编辑。按 Ctrl+Shift+Z 可重做。");
    }
    function redo() {
      if (!plan || !redoHistory.length) return note("没有可重做的编辑。", true);
      history.unshift(stateSnapshot("撤销前"));
      history = history.slice(0, 20);
      applySnapshot(redoHistory.shift());
      note("已重做上一步编辑。按 Ctrl+Z 可撤销。");
    }
    function changed(label) {
      dirty = true;
      exportResult = null;
      plan.previewStale = true;
      delete plan.sequenceReview;
      message = label;
      error = "";
      render();
    }
    function header() {
      if (screen === "editor" && plan) return `<header class="ae-header ae-edit-header">${button("input", "材料与声音", "arrow-left", "compact", 'aria-label="01 材料与声音"')}<div class="ae-project-heading"><input aria-label="剪辑项目名称" data-field="plan-title" value="${esc(plan.title || form.title)}" maxlength="80" /><span class="ae-save-status">${inputsDirty ? "材料变更待重新剪辑" : dirty ? "有未保存的修改" : "当前项目"}</span></div><div class="ae-layout-tools" role="group" aria-label="工作区布局">${button("pane:left", "", "panel-left", "compact", 'aria-label="显示或收起文稿素材区" title="文稿 / 素材"')}${button("pane:right", "", "panel-right", "compact", 'aria-label="显示或收起属性区" title="镜头 / 声音"')}${button("reset-layout", "", "panels-top-left", "compact", 'aria-label="恢复默认布局" title="恢复默认布局"')}</div><div class="ae-header-actions">${button("undo", "", "undo-2", "compact", `aria-label="撤销" title="撤销（Ctrl+Z）" ${history.length ? "" : "disabled"}`)}${button("redo", "", "redo-2", "compact", `aria-label="重做" title="重做（Ctrl+Shift+Z）" ${redoHistory.length ? "" : "disabled"}`)}${button("open", "打开项目", "folder-open", "compact")}${button("save", "保存项目", "save", "compact")}${button("history", "", "history", "compact", 'aria-label="版本记录" title="版本记录"')}${button("export", "导出", "download", "primary compact")}</div></header>`;
      return `<header class="ae-header"><div class="ae-heading"><h1>自动剪辑 <span>Agent</span></h1></div><nav class="ae-steps" aria-label="剪辑步骤">${button("input", "<b>01</b> 材料与声音", "", screen === "input" ? "active" : "", screen === "input" ? 'aria-current="step"' : "")}${icon("chevron-right")}${button("editor", "<b>02</b> 剪辑工作台", "", screen === "editor" ? "active" : "", `${!plan ? "disabled" : ""} ${screen === "editor" ? 'aria-current="step"' : ""}`)}</nav><div class="ae-header-actions">${button("recent", "最近任务", "history", "compact", busy() ? "disabled" : "")}${button("open", "打开项目", "folder-open", "compact", busy() ? "disabled" : "")}${button("save", "保存项目", "save", "compact", busy() ? "disabled" : "")}</div></header>`;
    }
    function inputView() {
      const problems = inputErrors();
      return `<div class="ae-input-grid">
        <section class="ae-card ae-script-card">
          <div class="ae-card-heading"><h2>${icon("file-text")} 最终稿</h2><small>按定稿内容剪辑</small></div>
          <label class="ae-title-field">项目名称<input data-field="title" maxlength="80" value="${esc(form.title)}" /></label>
          <div class="ae-script-tools">${button("paste-script", "粘贴文案", "clipboard-paste", "compact")}${button("script", "导入 TXT", "upload", "compact")}</div>
          <label class="ae-sr" for="ae-script">最终稿正文</label><textarea id="ae-script" data-field="script" placeholder="粘贴最终稿，或导入已经定稿的文案。\n\nAgent 会结合原片内容和配音节奏，为每段解说匹配镜头。">${esc(form.script)}</textarea>
          <div class="ae-field-foot"><span>可在剪辑工作台逐段修改</span><span data-script-count>${form.script.trim().length} 字</span></div>
        </section>
        <section class="ae-card ae-source-card">
          <div class="ae-card-heading"><h2>${icon("film")} 原片素材</h2>${button("videos", "添加", "plus", "compact", 'aria-label="添加原片"')}</div>
          <div class="ae-source-summary"><span>单集 / 多集</span><b>${form.videos.length} 个文件</b></div>
          <div class="ae-drop" data-drop="videos">${form.videos.length ? `<ol class="ae-files">${form.videos.map((v, i) => `<li><span class="ae-file-number">${String(i + 1).padStart(2, "0")}</span><div><strong title="${esc(v.path)}">${esc(v.name)}</strong><small>第 ${i + 1} 集 · 保留原片时间</small></div>${button(`up:${i}`, "", "arrow-up", "compact", `aria-label="上移 ${esc(v.name)}" ${i === 0 ? "disabled" : ""}`)}${button(`remove:${i}`, "", "x", "compact", `aria-label="移除 ${esc(v.name)}"`)}</li>`).join("")}</ol>` : `<div class="ae-drop-empty">${icon("clapperboard")}<strong>把原片拖到这里</strong>${button("videos", "选择视频", "plus", "compact")}<p>可以一次添加多集</p></div>`}</div>
          <p class="ae-source-tip">${icon("list-ordered")} 按集数排序，支持 MP4 / MOV / MKV</p>
        </section>
        <aside class="ae-card ae-setup-card">
          <div class="ae-card-heading"><h2>${icon("mic")} 解说声音</h2></div>
          <div class="ae-segment" role="group" aria-label="配音方式">${button("voice:library", "使用已存声音", "", form.voiceMode === "library" ? "active" : "", `aria-pressed="${form.voiceMode === "library"}"`)}${button("voice:audio", "导入配音", "", form.voiceMode === "audio" ? "active" : "", `aria-pressed="${form.voiceMode === "audio"}"`)}</div>
          <label class="ae-field">剪辑方式<select data-field="model"><option value="gemini-4-argon" ${form.model === "gemini-4-argon" ? "selected" : ""}>Gemini 4 Argon · 当前最强</option><option value="gemini-3.8-flash" ${form.model === "gemini-3.8-flash" ? "selected" : ""}>Gemini 3.8 Flash · 快速剪辑</option><option value="gemini-3.1-pro-preview" ${form.model === "gemini-3.1-pro-preview" ? "selected" : ""}>精细剪辑 · 人物动作优先</option><option value="gemini-3.7-flash" ${form.model === "gemini-3.7-flash" ? "selected" : ""}>快速剪辑 · 更快出初稿</option></select></label><p class="ae-help ae-model-help">精细剪辑适合追求画面准确；快速剪辑适合先出一版再调整。</p><details class="ae-awareness-config"><summary>全感知设置 <small>语言 / 场景 / 分镜 / 辅助词</small></summary><label class="ae-field">画面分析模型<select data-field="analysisModel"><option value="gemini-4-argon" ${form.analysisModel === "gemini-4-argon" ? "selected" : ""}>Gemini 4 Argon · 深度分析</option><option value="gemini-3.8-flash" ${form.analysisModel === "gemini-3.8-flash" ? "selected" : ""}>Gemini 3.8 Flash · 更快分析</option><option value="gemini-3.1-pro-preview" ${form.analysisModel === "gemini-3.1-pro-preview" ? "selected" : ""}>Gemini 3.1 Pro · 更细看画面</option><option value="gemini-3.7-flash" ${form.analysisModel === "gemini-3.7-flash" ? "selected" : ""}>Gemini 3.7 Flash · 更快分析</option></select></label><label class="ae-field">镜头规划模型<select data-field="planningModel"><option value="gemini-4-argon" ${form.planningModel === "gemini-4-argon" ? "selected" : ""}>Gemini 4 Argon · 深度规划</option><option value="gemini-3.8-flash" ${form.planningModel === "gemini-3.8-flash" ? "selected" : ""}>Gemini 3.8 Flash · 更快出稿</option><option value="gemini-3.1-pro-preview" ${form.planningModel === "gemini-3.1-pro-preview" ? "selected" : ""}>Gemini 3.1 Pro · 更严谨衔接</option><option value="gemini-3.7-flash" ${form.planningModel === "gemini-3.7-flash" ? "selected" : ""}>Gemini 3.7 Flash · 更快出稿</option></select></label><p class="ae-help ae-model-help">两个阶段会分别使用你选的模型；结果会记录在剪辑计划里。</p><label class="ae-field">花字方案<select data-field="captionPreset"><option value="standard" ${form.captionPreset === "standard" ? "selected" : ""}>标准白字 · 稳定叙事</option><option value="cinematic" ${form.captionPreset === "cinematic" ? "selected" : ""}>电影显现 · 逐句入场</option><option value="impact" ${form.captionPreset === "impact" ? "selected" : ""}>金色弹入 · 重点冲击</option><option value="highlight" ${form.captionPreset === "highlight" ? "selected" : ""}>金色跳动 · 重点提醒</option><option value="clean" ${form.captionPreset === "clean" ? "selected" : ""}>清爽无底 · 轻量对白</option><option value="custom" ${form.captionPreset === "custom" ? "selected" : ""}>自定义组合 · 分开调整</option></select></label><label class="ae-field">字幕样式<select data-field="captionStyle"><option value="standard" ${form.captionStyle === "standard" ? "selected" : ""}>标准字幕 · 白字黑描边</option><option value="emphasis" ${form.captionStyle === "emphasis" ? "selected" : ""}>强调字幕 · 金色加粗</option><option value="clean" ${form.captionStyle === "clean" ? "selected" : ""}>清爽字幕 · 白字轻描边</option></select></label><label class="ae-field">字幕动画<select data-field="captionAnimation"><option value="none" ${form.captionAnimation === "none" ? "selected" : ""}>静态字幕</option><option value="reveal" ${form.captionAnimation === "reveal" ? "selected" : ""}>逐句显现 · 更像极影花字</option><option value="pop" ${form.captionAnimation === "pop" ? "selected" : ""}>弹入强调 · 重点词更醒目</option><option value="pulse" ${form.captionAnimation === "pulse" ? "selected" : ""}>轻微跳动 · 重点句提醒</option></select></label><p class="ae-help ae-model-help">花字方案会同步样式、动画、预览、MP4 和剪映草稿；也可以切到自定义组合。</p><label class="ae-field">分析语言<select data-pref="language"><option value="auto" ${form.analysisPreferences.language === "auto" ? "selected" : ""}>自动识别原片语言</option><option value="zh-CN" ${form.analysisPreferences.language === "zh-CN" ? "selected" : ""}>中文优先</option><option value="original" ${form.analysisPreferences.language === "original" ? "selected" : ""}>保留原语言</option></select></label><label class="ae-field">场景重点<select data-pref="sceneMode"><option value="story" ${form.analysisPreferences.sceneMode === "story" ? "selected" : ""}>剧情连续与人物关系</option><option value="action" ${form.analysisPreferences.sceneMode === "action" ? "selected" : ""}>完整动作过程</option><option value="dialogue" ${form.analysisPreferences.sceneMode === "dialogue" ? "selected" : ""}>对白轮次与反应</option></select></label><label class="ae-field">分镜组织<select data-pref="storyboardMode"><option value="cinematic" ${form.analysisPreferences.storyboardMode === "cinematic" ? "selected" : ""}>电影叙事衔接</option><option value="chronological" ${form.analysisPreferences.storyboardMode === "chronological" ? "selected" : ""}>按原片时间顺序</option><option value="fast" ${form.analysisPreferences.storyboardMode === "fast" ? "selected" : ""}>证据充分时更紧凑</option></select></label><label class="ae-field">辅助词<textarea data-pref="assistWords" maxlength="240" rows="2" placeholder="例如：雨夜、红围巾、母女关系">${esc(form.analysisPreferences.assistWords)}</textarea></label><p class="ae-help">只作为分析偏好，最终仍以视频实际证据为准。</p></details><div class="ae-voice-config">${form.voiceMode === "library" ? `<label class="ae-field">声音<select data-field="voiceId" ${voiceState === "loading" ? "disabled" : ""}><option value="">${voiceState === "loading" ? "正在读取声音库…" : "请选择已保存的声音"}</option>${voices.map(v => `<option value="${esc(v.id)}" ${v.id === form.voiceId ? "selected" : ""}>${esc(v.name)}</option>`).join("")}</select></label><div class="ae-inline-actions">${button("refresh-voices", "刷新声音", "refresh-cw", "compact", voiceState === "loading" ? "disabled" : "")}${button("import-voice", "添加声音", "plus", "compact")}</div>${voiceError ? `<p class="ae-error-copy" title="${esc(voiceError)}">${esc(voiceError)}</p>` : !voices.length && voiceState !== "loading" ? `<p class="ae-help">添加一段清晰的人声作为配音参考。</p>` : ""}` : `<div class="ae-audio-import">${icon("audio-lines")}<strong>${form.audio ? esc(form.audio.name) : "使用已录好的解说音频"}</strong>${button("audio", form.audio ? "更换音频" : "选择配音文件", "upload", "compact")}${form.audio ? `<audio controls preload="metadata" src="${esc(mediaUrl(form.audio.path))}" aria-label="导入的配音试听"></audio>` : `<p>音频内容应与最终稿一致</p>`}</div>`}</div>
          <section class="ae-original-config"><div class="ae-card-heading"><h2>${icon("audio-lines")} 原声安排</h2><label class="ae-opening-inline">开头<select data-field="openingOriginal" aria-label="开头原声" ${form.originalMode === "none" ? "disabled" : ""}><option value="auto" ${form.openingOriginal === "auto" ? "selected" : ""}>自动</option><option value="before-first" ${form.openingOriginal === "before-first" ? "selected" : ""}>保留原声</option></select></label></div><div class="ae-segment" role="group" aria-label="原声模式">${button("original:highlight", "穿插原片", "", form.originalMode === "highlight" ? "active" : "", `aria-pressed="${form.originalMode === "highlight"}"`)}${button("original:none", "纯解说", "", form.originalMode === "none" ? "active" : "", `aria-pressed="${form.originalMode === "none"}"`)}</div><label class="ae-field ae-ratio-field">原片目标占比 <b data-ratio>${form.ratio}%</b><input type="range" data-field="ratio" min="1" max="50" step="1" value="${form.ratio}" ${form.originalMode === "none" ? "disabled" : ""} /></label><p class="ae-help">${form.originalMode === "none" ? "不自动插入原片；文案中的原片标注仍优先。" : form.openingOriginal === "before-first" ? "必须从真实完整原片中选出开头事件；没有证据就直接失败。" : "自动选择有叙事价值的完整原片；按目标占比穿插，文案标注仍优先。"}</p></section>
        </aside>
      </div><footer class="ae-footer"><div><strong>${problems.length ? "准备材料" : "材料已填写"}</strong><p>${!serviceReady("generate") ? "剪辑服务待接入 · 可先整理并保存项目" : esc(problems[0] || "根据最终稿与声音，开始匹配原片镜头")}</p></div><span class="ae-footer-flow">分析原片 ${icon("chevron-right")} 匹配镜头 ${icon("chevron-right")} 预览调整</span>${button("generate", "开始自动剪辑", "sparkles", "primary", !serviceReady("generate") ? 'disabled title="剪辑服务尚未接入"' : "")}</footer>`;
    }
    function failureDetails(value) {
      const raw = String(value || "").trim();
      if (!raw) return "";
      const parts = raw.split(/\n(?=\d+\.\s)/).map(text => text.trim()).filter(Boolean);
      const intro = parts[0] && !/^\d+\.\s/.test(parts[0]) ? parts.shift() : "";
      const items = parts.length ? parts : [raw];
      const guidance = [];
      if (/时长|帧|物理缺口|速度/.test(raw)) guidance.push("缩短对应解说，或补充能覆盖同一动作的连续原片；不能靠大幅慢放补时长。");
      if (/空降|时空断裂|前后文|铺垫/.test(raw)) guidance.push("补充事件前后的铺垫镜头，或调整文案顺序，让人物和地点先建立。");
      if (/无法读取|路径|权限|文件/.test(raw)) guidance.push("重新选择原片并确认文件仍在本机可读取位置。");
      return `<section class="ae-failure-details" aria-label="失败首因"><div class="ae-failure-heading"><strong>失败首因</strong><span>来自本次任务的真实返回</span></div>${intro ? `<p class="ae-failure-intro">${esc(intro)}</p>` : ""}<ol>${items.map(item => `<li>${esc(item.replace(/^\d+\.\s*/, ""))}</li>`).join("")}</ol>${guidance.length ? `<div class="ae-failure-guidance"><strong>根据这次失败可执行的处理</strong><ul>${guidance.map(item => `<li>${esc(item)}</li>`).join("")}</ul></div>` : ""}<p class="ae-failure-next">请先按上面的首因调整文案或补充能覆盖该段的原片，再重新发起；系统不会用无依据的画面替代缺失证据。</p></section>`;
    }
    function taskView() {
      const stages = ["检查材料", "全感知分析", "匹配镜头", "连续成片复核"];
      const failed = job.state === "failed", cancelled = job.state === "cancelled", unknown = job.statusUnknown;
      const receipt = job.analysisReceipt;
      const receiptLabel = { pending: "等待真实模型收据", running: "正在记录真实模型调用", partial: "已记录部分模型调用", done: "真实模型调用已完成", failed: "真实模型调用有失败" }[receipt?.status] || "未取得模型收据";
      const receiptView = receipt ? `<section class="ae-analysis-receipt" aria-live="polite"><h3>全感知分析收据</h3><p>${esc(receiptLabel)} · ${Number(receipt.calls || 0)} 次调用</p>${receipt.stages?.length ? `<ul>${receipt.stages.map(item => `<li><strong>${esc(item.stage)}</strong><small>${esc(item.model || "未记录模型")} · ${esc(item.status || "未结束")}</small></li>`).join("")}</ul>` : `<small>任务目录中还没有模型调用收据。</small>`}</section>` : "";
      return `<div class="ae-job-layout"><section class="ae-card ae-job-main ${failed ? "is-failed" : ""}" aria-busy="${busy() ? "true" : "false"}"><div class="ae-job-symbol ${busy() ? "is-working" : ""}">${icon(failed ? "circle-alert" : cancelled ? "circle-pause" : "clapperboard")}</div><p class="ae-eyebrow">${esc(form.title)}</p><h2>${unknown ? "需要查看任务状态" : failed ? "这次剪辑未完成" : cancelled ? "任务已停止" : job.state === "stopping" ? "正在停止任务" : "Agent 正在准备你的成片"}</h2><p id="ae-job-status" class="ae-job-copy" role="status" aria-live="polite">${esc(failed ? job.error : cancelled ? "材料和已完成的项目仍保留在当前工作台。" : job.phase)}</p>${failed ? failureDetails(job.error) : ""}${busy() ? `<progress ${Number.isFinite(job.progress) ? `value="${job.progress}" max="100"` : ""} aria-label="当前任务进度" aria-describedby="ae-job-status"></progress>` : ""}<ol class="ae-job-stages">${stages.map((s, i) => `<li class="${i < job.stage ? "done" : i === job.stage ? "current" : ""}"><span>${i < job.stage ? icon("check") : i + 1}</span><div><strong>${s}</strong><small>${i < job.stage ? "已完成" : i === job.stage ? failed ? "在这里遇到问题" : cancelled ? "已停止" : "正在处理" : "等待前序完成"}</small></div></li>`).join("")}</ol><div class="ae-job-actions">${busy() ? button("cancel", job.state === "stopping" ? "等待停止确认…" : "停止任务", "square", "", job.state === "stopping" ? "disabled" : "") : `${button("back", "返回检查材料", "arrow-left")}${button(unknown ? "resume" : "retry", unknown ? "查看当前任务" : "重新发起", "refresh-cw", "primary", !serviceReady(job.action) ? "disabled" : "")}`}</div></section><aside class="ae-card ae-job-aside"><h2>本次剪辑</h2><dl><dt>最终稿</dt><dd>${form.script.trim().length} 字</dd><dt>原片素材</dt><dd>${form.videos.length} 个文件</dd><dt>配音</dt><dd>${esc(form.voiceMode === "audio" ? form.audio?.name : voices.find(v => v.id === form.voiceId)?.name || "已选声音")}</dd><dt>原声安排</dt><dd>${form.originalMode === "none" ? "纯解说" : `${form.ratio}% 时长占比${form.openingOriginal === "before-first" ? " · 保留开头原声" : " · 自动开头"}`}</dd></dl>${receiptView}<div class="ae-route-note">${icon("layers")}<p>完成后进入预览工作台。可以逐段改字幕、重配音、换镜头，也可以恢复之前的版本。</p></div>${job.id ? `<small class="ae-task-id">任务 ${esc(job.id)}</small>` : ""}</aside></div>`;
    }
    function editorView() {
      const block = activeBlock(), shot = block.shots[shotIndex];
      const source = plan.sources.find(s => s.id === (previewSourceId || shot?.sourceId));
      const evidenceScene = shot?.evidenceId && Array.isArray(plan.scenes) ? plan.scenes.find(scene => scene.id === shot.evidenceId) : null;
      const evidenceAssetPath = shot?.id ? plan.assets?.shots?.[shot.id]?.path : "";
      const problems = issues(), fullPreview = !previewSourceId && plan.previewPath && !plan.previewStale;
      const sequenceReview = plan.sequenceReview && typeof plan.sequenceReview === "object" ? plan.sequenceReview : null;
      const reviewChecks = sequenceReview?.checks && typeof sequenceReview.checks === "object" ? sequenceReview.checks : null;
      const reviewReady = Boolean(sequenceReview && !plan.previewStale && reviewChecks);
      const reviewStatus = reviewReady ? (sequenceReview.allConsistent ? "复核通过" : "需要检查") : "待复核";
      const reviewStatusClass = reviewReady && sequenceReview.allConsistent ? "pass" : reviewReady ? "warning" : "pending";
      const reviewLabels = { storyFlow: "叙事衔接", actionMeaning: "动作与文案", soundContinuity: "声音连续", captionReadability: "字幕可读" };
      const reviewRows = reviewChecks ? Object.entries(reviewLabels).filter(([key]) => reviewChecks[key]).map(([key, label]) => {
        const item = reviewChecks[key];
        const verdict = item.verdict === "pass" ? "通过" : item.verdict === "fail" ? "不通过" : "待确认";
        const verdictClass = item.verdict === "pass" ? "pass" : item.verdict === "fail" ? "warning" : "pending";
        const moments = Array.isArray(item.moments) ? item.moments : [];
        const locations = moments.flatMap(moment => {
          const start = Number.isFinite(Number(moment.start)) ? Number(moment.start) : Number.isFinite(Number(moment.startFrame)) && Number.isFinite(Number(sequenceReview?.clock?.fps)) ? Number(moment.startFrame) / Number(sequenceReview.clock.fps) : null;
          return start === null || !Array.isArray(moment.blockIds) ? [] : moment.blockIds.filter(blockId => plan.blocks.some(block => block.id === blockId)).map(blockId => ({ blockId, start }));
        }).filter((entry, index, all) => all.findIndex(item => item.blockId === entry.blockId && item.start === entry.start) === index).slice(0, 3);
        const locateButtons = locations.map(location => button(`review-moment:${encodeURIComponent(location.blockId)}`, `定位 ${time(location.start)}`, "locate-fixed", "compact ae-review-moment", `data-review-time="${location.start}" aria-label="定位${esc(label)} ${time(location.start)}"`)).join("");
        return `<li><span>${label}</span><b class="ae-review-verdict ${verdictClass}">${verdict}</b><p>${esc(item.reason)}</p>${locateButtons ? `<div class="ae-review-locations">${locateButtons}</div>` : ""}</li>`;
      }).join("") : "";
      const path = fullPreview ? plan.previewPath : source?.path;
      const total = Math.max(...plan.blocks.map(b => b.end));
      const captionStyle = plan.output?.captionStyle || form.captionStyle || "standard";
      const captionAnimation = plan.output?.captionAnimation || form.captionAnimation || "none";
      const displayCues = displayCaptions(plan.blocks, plan.output?.fps || 30);
      const originalPercent = 100 * plan.blocks.filter(b => b.kind === "original").reduce((sum, b) => sum + b.end - b.start, 0) / total;
      const previewTitle = previewSourceId ? "素材预览" : fullPreview ? "成片预览" : "选中镜头预览";
      const redubVoiceId = block.redubVoiceId ?? form.voiceId;
      const redubControls = block.kind === "narration" ? `<label class="ae-field">重配参考声音<select data-field="block-voiceId" ${voiceState === "loading" ? "disabled" : ""}><option value="">请选择参考声音</option>${voices.map(v => `<option value="${esc(v.id)}" ${v.id === redubVoiceId ? "selected" : ""}>${esc(v.name)}</option>`).join("")}</select></label><div class="ae-inline-actions">${button("refresh-voices", "刷新声音", "refresh-cw", "compact")}${button("import-redub-voice", "添加参考声音", "plus", "compact")}</div><p class="ae-help">仅用于重配当前段，已有配音和镜头保持到你发起重配。</p>` : "";
      const start = block.start + block.shots.slice(0, shotIndex).reduce((n, t) => n + shotDuration(t), 0);
      const splitter = (axis, label, controls) => `<div class="ae-splitter ae-splitter-${axis}" data-split="${axis}" role="separator" tabindex="0" aria-label="${label}" aria-orientation="${axis === "timeline" ? "horizontal" : "vertical"}" aria-controls="${controls}" title="拖动调整；方向键微调${axis === "timeline" ? "" : "；回车收起"}"></div>`;
      return `<div class="ae-editor-grid">
        <section class="ae-card ae-blocks" id="ae-document-panel" aria-label="文稿与素材">
          <div class="ae-panel-tabs" role="group" aria-label="左侧内容">${button("shelf:script", "解说段落", "captions", shelfTab === "script" ? "active" : "", `aria-pressed="${shelfTab === "script"}"`)}${button("shelf:media", "原片素材", "film", shelfTab === "media" ? "active" : "", `aria-pressed="${shelfTab === "media"}"`)}</div>
          <div class="ae-shelf-summary">${shelfTab === "script" ? `${plan.blocks.length} 段 · ${time(total)} · 原片 ${originalPercent.toFixed(1)}%` : `${plan.sources.length} 集原片 · 点击预览`}</div>
          ${shelfTab === "script" ? `<div class="ae-block-list">${plan.blocks.map((b, i) => `<section class="ae-document-row ${i === selected ? "active" : ""}"><label class="ae-batch-select"><input type="checkbox" data-batch-block="${i}" aria-label="选择第 ${i + 1} 段批量操作" ${batchBlocks.has(b.id) ? "checked" : ""} ${b.kind === "original" ? "disabled" : ""} /><span>批量</span></label><button type="button" class="ae-block ${i === selected ? "active" : ""}" data-ae="block:${i}" aria-pressed="${i === selected}"><span class="ae-block-meta"><b>${String(i + 1).padStart(2, "0")}</b><span>${b.kind === "original" ? "原片" : "解说"}</span><time>${time(b.start)}</time></span>${i !== selected ? `<p>${esc(textDrafts.get(b.id) ?? b.text)}</p>` : ""}<small>${b.shots.length} 个镜头${b.manual ? " · 已手动调整" : ""}${b.needsRedub ? " · 待重配音" : ""}</small></button>${i === selected ? `<textarea data-field="block-text" aria-label="字幕 / 文案" rows="4">${esc(textDrafts.get(b.id) ?? b.text)}</textarea>` : ""}</section>`).join("")}</div><div class="ae-document-footer">${button("apply-text", "保存文字修改", "check", "compact")}<span>仅修改当前段</span>${batchBlocks.size ? `${button("replace-batch", `批量替换文案（${batchBlocks.size}）`, "replace", "compact", !serviceReady("replace_batch") || busy() ? "disabled" : "")}${button("redub-batch", `批量重配音（${batchBlocks.size}）`, "mic", "compact", !serviceReady("redub_batch") || busy() ? "disabled" : "")}${button("rematch-batch", `批量换镜（${batchBlocks.size}）`, "refresh-cw", "compact", !serviceReady("rematch_batch") || busy() ? "disabled" : "")}` : ""}</div>` : `<div class="ae-media-list">${plan.sources.map(v => `<button type="button" class="ae-media-item ${previewSourceId === v.id ? "active" : ""}" data-ae="source:${esc(v.id)}"><span class="ae-media-poster">${plan.assets?.sources?.[v.id]?.path ? `<img src="${esc(mediaUrl(plan.assets.sources[v.id].path))}" alt="" />` : icon("film")}<small>${v.duration ? time(v.duration) : "原片"}</small></span><strong>${esc(v.name)}</strong><small>原片素材</small></button>`).join("")}</div>`}
        </section>${splitter("left", "调整文稿素材区宽度", "ae-document-panel")}
        <section class="ae-card ae-viewer"><div class="ae-card-heading"><h2>${previewTitle}</h2><span class="ae-badge">${fullPreview ? "成片" : "原片"}</span></div>
          <div class="ae-video-stage" tabindex="0" role="group" aria-label="预览操作区" aria-keyshortcuts="Space ArrowLeft ArrowRight Home End J K L">${mediaUrl(path) ? `<video preload="metadata" playsinline src="${esc(mediaUrl(path))}" data-block="${esc(block.id)}" data-shot="${esc(shot?.id)}" data-preview="${previewSourceId ? "source" : fullPreview ? "full" : "shot"}" aria-label="${fullPreview ? "成片预览" : "原片镜头预览"}" ${!fullPreview && !previewSourceId && block.kind === "narration" ? "muted" : ""}></video>${!previewSourceId && !fullPreview && block.kind === "narration" && Array.isArray(block.captions) && !block.needsRedub ? `<div class="ae-preview-caption ae-caption-${captionStyle}" data-preview-caption data-caption-style="${esc(captionStyle)}" data-caption-animation="${esc(captionAnimation)}" aria-live="polite">${esc(captionAt(block, start))}</div>` : ""}` : `<div class="ae-preview-empty">${icon("film")}<strong>这一段还没有可预览的镜头</strong><p>在右侧选择镜头，或重新匹配这一段。</p></div>`}<div class="ae-video-error" hidden></div></div>
          <div class="ae-transport"><span class="ae-playback-time"><b data-playback-time>${time(previewSourceId ? 0 : start)}</b><span>/ ${time(previewSourceId ? source?.duration || 0 : total)}</span></span><div>${button("previous", "", "skip-back", "compact", 'aria-label="上一段"')}${button("play", "", "play", "compact ae-play-button", `aria-label="播放预览" ${!mediaUrl(path) ? "disabled" : ""}`)}${button("next", "", "skip-forward", "compact", 'aria-label="下一段"')}</div><span class="ae-shuttle-state" data-shuttle-state aria-live="polite">${shuttleDirection ? `${shuttleDirection === "j" ? "倒放" : "正放"} ×${shuttleSpeed}` : ""}</span>${button("fullscreen", "", "maximize", "compact", 'aria-label="全屏预览"')}</div>
          <input class="ae-seek" type="range" data-field="seek" aria-label="预览播放位置" min="0" max="${previewSourceId ? source?.duration || total : total}" value="${previewSourceId ? 0 : start}" step="0.01" ${!mediaUrl(path) ? "disabled" : ""} />
          <div class="ae-preview-info"><span title="${esc(source?.name || "")}">${source ? esc(source.name) : "等待选择原片"}</span><span>${plan.previewStale && !previewSourceId ? "镜头预览 · 成片待更新" : shot && !previewSourceId ? `${time(shot.in)} — ${time(shot.out)}` : "素材预览"}</span></div>
        </section>
        ${splitter("right", "调整属性区宽度", "ae-property-panel")}<aside class="ae-card ae-inspector" id="ae-property-panel" aria-label="当前片段属性"><div class="ae-card-heading"><h2>第 ${selected + 1} 段</h2><span class="ae-badge">${block.kind === "original" ? "原片" : "解说"}</span></div>
          <div class="ae-panel-tabs" role="group" aria-label="调整内容">${button("inspector:shots", "镜头", "", inspectorTab === "shots" ? "active" : "", `aria-pressed="${inspectorTab === "shots"}"`)}${button("inspector:text", "声音", "", inspectorTab === "text" ? "active" : "", `aria-pressed="${inspectorTab === "text"}"`)}</div>
        ${inspectorTab === "text" ? `<div class="ae-text-inspector"><div class="ae-property-label">${block.kind === "original" ? "原片声音" : "解说配音"}<span>${time(block.end - block.start)}</span></div><p class="ae-audio-excerpt">${esc(block.text)}</p>${redubControls}${block.audio?.path ? `<audio controls preload="metadata" src="${esc(mediaUrl(block.audio.path))}" aria-label="选中段落配音试听"></audio>` : `<p class="ae-help">${block.kind === "original" ? "原声随选中镜头播放。" : "当前段落还没有可试听的配音。"}</p>`}<fieldset class="ae-audio-mix"><legend>这段声音</legend><label class="ae-field">音量 <output data-audio-volume>${Math.round((Number.isFinite(Number(block.audioMix?.volume)) ? Number(block.audioMix.volume) : 1) * 100)}%</output><input type="range" data-field="block-audio-volume" aria-label="当前段落音量" min="0" max="2" step="0.05" value="${Number.isFinite(Number(block.audioMix?.volume)) ? Number(block.audioMix.volume) : 1}" /></label><label class="ae-check"><input type="checkbox" data-field="block-audio-muted" aria-label="静音当前段" ${block.audioMix?.muted === true ? "checked" : ""} />静音当前段</label><p class="ae-help">只改当前段的原片声或解说声；保存后更新预览/导出。</p></fieldset></div>` : `<div class="ae-shots-inspector"><div class="ae-shelf-summary">${block.shots.length} 个镜头 · 当前 ${shot ? shotIndex + 1 : 0} / ${block.shots.length}</div><div class="ae-shot-list">${block.shots.map((t, i) => `<button type="button" data-ae="shot:${i}" class="ae-shot ${i === shotIndex ? "active" : ""}" aria-pressed="${i === shotIndex}"><b>${i + 1}</b><span>${esc(plan.sources.find(v => v.id === t.sourceId)?.name || "原片缺失")}<small>${time(t.in)} — ${time(t.out)}</small></span>${t.manual ? icon("pin") : icon("film")}</button>`).join("")}</div>${button("replace", shot ? "更换 / 调整镜头" : "添加镜头", "replace", "compact")}${shot?.evidence ? `<div class="ae-evidence">${evidenceAssetPath ? `<figure class="ae-evidence-visual"><img src="${esc(mediaUrl(evidenceAssetPath))}" alt="镜头代表帧" loading="lazy" /><figcaption>真实分析代表帧 · ${time(shot.in)} — ${time(shot.out)}</figcaption></figure>` : ""}<div class="ae-evidence-head"><div class="ae-evidence-head-main"><small>选择依据</small>${evidenceObservationLabel(evidenceScene)}</div>${Number.isFinite(Number(shot.confidence)) ? `<b>${Math.round(Number(shot.confidence) * 100)}% 镜头匹配</b>` : ""}</div><p>${esc(shot.evidence)}</p><dl class="ae-evidence-meta"><div><dt>原片范围</dt><dd>${esc(plan.sources.find(v => v.id === shot.sourceId)?.name || "原片缺失")} · ${time(shot.in)} — ${time(shot.out)}</dd></div>${shot.evidenceId ? `<div><dt>证据编号</dt><dd>${esc(shot.evidenceId)}</dd></div>` : ""}</dl>${evidenceScene ? `<details class="ae-evidence-detail"><summary>查看分析事实</summary>${evidenceScene.description || evidenceScene.speech || evidenceScene.visibleSubjects?.length || evidenceScene.location || evidenceScene.heardSpeaker ? `<dl class="ae-evidence-meta">${evidenceScene.description ? `<div><dt>画面描述</dt><dd>${esc(evidenceScene.description)}</dd></div>` : ""}${evidenceScene.speech ? `<div><dt>对应对白</dt><dd>${esc(evidenceScene.speech)}</dd></div>` : ""}${Array.isArray(evidenceScene.visibleSubjects) && evidenceScene.visibleSubjects.length ? `<div><dt>可见主体</dt><dd>${esc(evidenceScene.visibleSubjects.join("、"))}</dd></div>` : ""}${evidenceScene.location ? `<div><dt>场景</dt><dd>${esc(evidenceScene.location)}</dd></div>` : ""}${evidenceScene.heardSpeaker ? `<div><dt>听见声源</dt><dd>${esc(evidenceScene.heardSpeaker)}</dd></div>` : ""}</dl>` : ""}${evidenceObservationView(evidenceScene)}</details>` : ""}</div>` : ""}</div>`}
          <div class="ae-property-footer">${block.needsTiming ? button("retime", "按新配音调整时长", "timer", "compact", !serviceReady("retime") || busy() ? "disabled" : "") : ""}<div class="ae-inspector-actions">${button("redub", "重配这一段", "mic", "compact", !serviceReady("redub") || busy() || block.kind === "original" ? "disabled" : "")}${button("rematch", "重新匹配镜头", "refresh-cw", "compact", !serviceReady("rematch") || busy() || block.kind === "original" ? "disabled" : "")}</div><p class="ae-help ${block.needsRedub ? "warning" : ""}">${block.needsRedub ? "文字已修改，配音需要重新生成。" : serviceReady("redub") && serviceReady("rematch") ? "重配音保留镜头；重新匹配需单独发起。" : "配音与匹配服务待接入，可手动修改。"}</p></div>
        </aside>
      </div>${splitter("timeline", "调整时间线高度", "ae-timeline-panel")}
      <section class="ae-card ae-timeline" id="ae-timeline-panel" role="region" aria-label="时间线编辑区"><div class="ae-timeline-toolbar"><h2>${icon("panels-top-left")} 时间线 <span>${time(total)}</span></h2><span class="ae-timeline-state ${problems.length ? "warning" : ""}">${problems.length ? `${problems.length} 处待检查` : "选择片段，在两侧调整"}</span><details class="ae-review"><summary class="ae-review-badge ${reviewStatusClass}" aria-controls="ae-review-details" aria-expanded="false"><span>质量复核</span><b>${reviewStatus}</b></summary>${reviewRows ? `<ul id="ae-review-details" class="ae-review-list">${reviewRows}</ul>` : `<p id="ae-review-details" class="ae-review-empty">${plan.previewStale ? "时间线已有修改，需更新预览后重新复核。" : "当前计划还没有真实的连续成片复核结果。"}</p>`}</details>${button("shortcuts", "", "keyboard", "compact", 'aria-label="预览快捷键" title="预览快捷键"')}<div class="ae-zoom-controls">${plan.previewStale ? button("render", "更新预览", "refresh-cw", "compact", !serviceReady("render") || busy() || problems.length || plan.blocks.some(b => b.needsRedub) ? "disabled" : "") : ""}${button("fit", "适应", "scan", "compact")}<label>${icon("zoom-in")}<input type="range" min="100" max="400" step="25" data-field="timelineZoom" value="${timelineZoom}" aria-label="时间线缩放" /></label><span data-zoom-label>${timelineZoom}%</span></div></div><div class="ae-timeline-scroll"><div class="ae-timeline-content" style="width:${timelineZoom}%"><div class="ae-ruler"><span>轨道</span><div>${[0, .125, .25, .375, .5, .625, .75, .875, 1].map(p => `<time>${time(total * p)}</time>`).join("")}</div></div>${[["视频", "film", "video"], ["解说", "mic", "narration"], ["字幕", "captions", "subtitle"]].map(([label, symbol, kind]) => `<div class="ae-track ae-track-${kind}" role="group" aria-label="${label}轨"><strong>${icon(symbol)}${label}</strong><div class="ae-track-clips">${plan.blocks.map((b, i) => {
        if (["narration", "original"].includes(kind) && b.kind !== kind) return "";
        if (kind === "subtitle") {
          return displayCues.filter(cue => cue.blockIndex === i).map(cue => `<button type="button" data-ae="track:subtitle,${i}" class="ae-track-clip subtitle ${i === selected && selectionKind === kind ? "selected" : ""}" style="left:${cue.start / total * 100}%;width:${(cue.end - cue.start) / total * 100}%" title="${esc(cue.text)}" aria-label="字幕轨第 ${i + 1} 段：${esc(cue.text)}"><span class="ae-track-label">${esc(cue.text)}</span></button>`).join("");
        }
        if (kind === "video") {
          let cursor = b.start;
          return b.shots.map((t, j) => {
            const left = cursor; cursor += shotDuration(t);
            const name = plan.sources.find(v => v.id === t.sourceId)?.name || "原片缺失";
            const trimHandle = b.kind === "narration" ? `<span class="ae-trim-handle" data-trim="${i},${j},right" role="slider" tabindex="0" aria-label="拖拽调整第 ${i + 1} 段镜头 ${j + 1} 出点" title="拖拽调整出点"></span>` : "";
            return `<button type="button" data-ae="clip:${i},${j}" class="ae-track-clip video ${b.kind === "original" ? "is-original" : ""} ${i === selected && j === shotIndex && selectionKind === "video" ? "selected" : ""}" style="left:${left / total * 100}%;width:${shotDuration(t) / total * 100}%" aria-label="视频轨第 ${i + 1} 段${j ? `镜头 ${j + 1}` : ""}" title="${esc(name)} · ${time(t.in)} — ${time(t.out)}"><span class="ae-timeline-shot">${plan.assets?.shots?.[t.id]?.path ? `<img src="${esc(mediaUrl(plan.assets.shots[t.id].path))}" alt="" />` : icon("film")}<span><b>${i + 1}.${j + 1} · ${esc(name)}</b><small>${b.kind === "original" ? "原声 · " : ""}${time(t.in)} — ${time(t.out)}</small></span></span>${trimHandle}</button>`;
          }).join("");
        }
        return `<button type="button" data-ae="track:${kind},${i}" class="ae-track-clip ${kind} ${i === selected && selectionKind === kind ? "selected" : ""}" style="left:${b.start / total * 100}%;width:${(b.end - b.start) / total * 100}%" title="第 ${i + 1} 段：${esc(b.text)}" aria-label="${label}轨第 ${i + 1} 段">${["narration", "original"].includes(kind) && plan.assets?.audio?.[b.id]?.path ? `<img class="ae-waveform" src="${esc(mediaUrl(plan.assets.audio[b.id].path))}" alt="" />` : ""}<span class="ae-track-label">${esc(b.text)}</span></button>`;
      }).join("")}</div></div>`).join("")}<div class="ae-playhead-rail"><div class="ae-playhead" style="left:${start / total * 100}%"><span></span></div></div></div></div>${problems.length ? `<div class="ae-issues" role="status">${icon("circle-alert")}${problems.map(p => button(`block:${p.index}`, esc(p.text), "", "compact ae-link")).join("")}</div>` : ""}</section>`;
    }
    function dialogView() {
      const block = activeBlock(), shot = block?.shots[shotIndex];
      let body = "", title = "";
      if (dialog === "recent") {
        title = "最近的剪辑任务";
        body = recentJobs.length ? `<div class="ae-history">${recentJobs.map(item => `<div><span><strong>${esc(item.message)}</strong><small>${esc(new Date(item.createdAt * 1000).toLocaleString("zh-CN"))}</small></span>${button(`job:${item.id}`, item.status === "done" ? "打开结果" : ["running", "stopping"].includes(item.status) ? "查看进度" : "恢复材料", "folder-open", "compact")}</div>`).join("")}</div>` : `<p class="ae-help">还没有剪辑任务。</p>`;
      } else if (dialog === "replace-batch") {
        title = `批量替换 ${batchBlocks.size} 段文案`;
        body = `<p class="ae-help">只修改所选解说段。替换后会清除旧字幕并标记待重配音，原声对白和镜头保持不变。</p><label class="ae-field">查找文案<input name="batchFind" aria-label="查找文案" maxlength="120" /></label><label class="ae-field">替换为<input name="batchReplace" aria-label="替换为" maxlength="120" /></label>${button("apply-batch-replace", "开始批量替换", "replace", "primary")}`;
      } else if (dialog === "redub-batch") {
        title = `批量重配 ${batchBlocks.size} 段解说`;
        body = `<p class="ae-help">所选段落：${plan.blocks.flatMap((b, i) => batchBlocks.has(b.id) ? [i + 1] : []).join("、")}。生成全部配音后统一应用，保留当前镜头；时长变化会标记为待调整。</p><label class="ae-field">批量重配参考声音<select name="batchVoiceId"><option value="">请选择参考声音</option>${voices.map(v => `<option value="${esc(v.id)}" ${v.id === form.voiceId ? "selected" : ""}>${esc(v.name)}</option>`).join("")}</select></label>${button("apply-batch-redub", "开始批量重配音", "mic", "primary")}`;
      } else if (dialog === "rematch-batch") {
        title = `批量换镜 ${batchBlocks.size} 段解说`;
        body = `<p class="ae-help">所选段落：${plan.blocks.flatMap((b, i) => batchBlocks.has(b.id) ? [i + 1] : []).join("、")}。按当前真实配音重新选择镜头；全部核对通过后一次应用，未选段保持不变。</p>${button("apply-batch-rematch", "开始批量换镜", "refresh-cw", "primary")}`;
      } else if (dialog === "replace") {
        title = "调整选中镜头";
        const allowDissolve = dissolveAllowed(plan, selected, shotIndex, shot || {});
        const transition = shot?.transitionIn || "cut";
        body = `<p class="ae-help">保留当前段的位置和配音时钟。修改起止时间后，会检查镜头与声音的时长是否一致；人工调整会保留选镜依据和连续性记录。</p><label class="ae-field">原片<select name="sourceId">${plan.sources.map(s => `<option value="${esc(s.id)}" ${s.id === shot?.sourceId ? "selected" : ""}>${esc(s.name)}</option>`).join("")}</select></label><div class="ae-time-inputs"><label class="ae-field">原片入点（秒）<input name="in" type="number" min="0" step="0.1" value="${shot?.in ?? 0}" /></label><label class="ae-field">原片出点（秒）<input name="out" type="number" min="0" step="0.1" value="${shot?.out ?? block.end - block.start}" /></label></div><label class="ae-field">镜头切换<select name="transitionIn" aria-describedby="ae-transition-help"><option value="cut" ${transition === "cut" ? "selected" : ""}>硬切</option><option value="dissolve" ${transition === "dissolve" ? "selected" : ""} ${!allowDissolve && transition !== "dissolve" ? "disabled" : ""}>叠化（已核实场景转换）</option></select></label><p id="ae-transition-help" class="ae-help">${allowDissolve ? "当前镜头满足场景转换条件，可以使用 0.2 秒叠化。" : "叠化只用于已核实的解说场景转换；当前镜头保留硬切。"}</p>${button("apply-shot", "应用到当前镜头", "check", "primary")}`;
      } else if (dialog === "shortcuts") {
        title = "预览快捷键";
        body = `<p class="ae-help">先点击预览画面或用 Tab 移到预览操作区，再使用以下按键。输入文字、调整滑块和面板时保留原有按键功能。</p><dl class="ae-shortcut-list"><dt><kbd>Space</kbd></dt><dd>播放 / 暂停</dd><dt><kbd>J</kbd> / <kbd>K</kbd> / <kbd>L</kbd></dt><dd>倒放 / 停止 / 正放；连续按 J 或 L 可加速</dd><dt><kbd>←</kbd> / <kbd>→</kbd></dt><dd>暂停并按项目帧率后退 / 前进一帧</dd><dt><kbd>Home</kbd> / <kbd>End</kbd></dt><dd>定位开头 / 最后一帧</dd></dl><p class="ae-help">成片及选中镜头按时间线定位；素材预览按当前原片定位。逐帧操作不会改变镜头、字幕或声音。</p>`;
      } else if (dialog === "history") {
        title = "版本记录";
        body = `<p class="ae-help">保留最近 20 次完整记录，随项目一起保存。恢复时同时恢复文字、镜头、声音和素材设置。</p><section class="ae-history-section"><h3>项目版本</h3>${history.length ? `<div class="ae-history">${history.map(h => `<div><span><strong>${esc(h.label)}</strong><small>${esc(h.at)} · ${h.plan.blocks.length} 段</small></span>${button(`restore:${h.id}`, "恢复此版", "rotate-ccw", "compact")}</div>`).join("")}</div>` : `<div class="ae-dialog-empty">还没有编辑记录。第一次修改时会自动保留当前版本。</div>`}</section><section class="ae-history-section"><h3>AI 执行历史</h3><p class="ae-help">这里显示服务真实返回的任务状态；失败任务仍可恢复材料和查看首因。</p>${recentJobs.length ? `<div class="ae-history">${recentJobs.map(item => `<div><span><strong>${esc(item.message)}</strong><small>${esc(new Date(item.createdAt * 1000).toLocaleString("zh-CN"))} · ${esc(item.status)}</small></span>${button(`job:${item.id}`, item.status === "done" ? "打开结果" : ["running", "stopping"].includes(item.status) ? "查看进度" : "恢复材料", "folder-open", "compact")}</div>`).join("")}</div>` : `<div class="ae-dialog-empty">还没有执行记录。</div>`}</section>`;
      } else if (dialog === "export") {
        title = "导出剪辑结果";
        const invalid = inputsDirty || issues().length || plan.blocks.some(b => b.needsRedub);
        body = `<p class="ae-help">${invalid ? "当前仍有未应用的材料设置、待处理的问题或待重配音的段落，请完成后再导出。" : "选择交付方式，保留当前项目，之后还可以继续修改。"}</p><div class="ae-export-options">${button("export:jianying", `${icon("layers")}<span><strong>剪映草稿</strong><small>原声随视频保留，解说与字幕独立</small></span>${icon("chevron-right")}`, "", "", !serviceReady("export") || invalid ? "disabled" : "")}${button("export:mp4", `${icon("video")}<span><strong>成片 MP4</strong><small>合成可直接播放的视频</small></span>${icon("chevron-right")}`, "", "", !serviceReady("export") || invalid ? "disabled" : "")}</div>${!serviceReady("export") ? `<p class="ae-help">导出服务尚未接入。现在可以保存剪辑项目，保留这次调整。</p>` : ""}${button("save", "保存剪辑项目", "save", "compact")}`;
      }
      return `<dialog class="ae-dialog" aria-labelledby="ae-dialog-title"><div class="ae-card-heading"><h2 id="ae-dialog-title">${title}</h2>${button("close", "", "x", "compact", 'aria-label="关闭窗口"')}</div><div class="ae-dialog-error" role="alert"></div>${body}</dialog>`;
    }
    function render() {
      if (disposed) return;
      const oldVideo = root.querySelector("video");
      const playback = oldVideo && { src: oldVideo.getAttribute("src"), mode: oldVideo.dataset.preview, block: oldVideo.dataset.block, shot: oldVideo.dataset.shot, at: oldVideo.currentTime, playing: !oldVideo.paused };
      root.querySelectorAll("video,audio").forEach(m => m.pause());
      const focused = root.contains(document.activeElement) ? document.activeElement : null;
      const focusKey = focused?.dataset.field;
      const selection = focused && /^(TEXTAREA|INPUT)$/.test(focused.tagName) ? [focused.selectionStart, focused.selectionEnd] : null;
      const scrollSelector = ".ae-body,.ae-block-list,.ae-shot-list,.ae-timeline-scroll";
      const scrolls = [...root.querySelectorAll(scrollSelector)].map(n => [n.className, n.scrollTop, n.scrollLeft]);
      root.dataset.screen = screen;
      const notice = exportResult && !error && message === "导出完成。"
        ? `<section class="ae-notice ae-export-success" role="status">${icon("circle-check")}<strong>导出完成</strong><span title="${esc(exportResult.path)}">${esc(exportResult.path)}</span>${button("open-export", "打开导出文件", "folder-open", "compact")}</section>`
        : `<div class="ae-notice ${error ? "error" : ""}" role="${error ? "alert" : "status"}" ${!error && !message ? "hidden" : ""}>${icon(error ? "circle-alert" : "check")}${esc(error || message)}</div>`;
      root.innerHTML = `${header()}${screen === "editor" ? "" : notice}<div class="ae-body ${screen === "editor" ? "is-editor" : ""}">${job && screen === "task" ? taskView() : screen === "editor" && plan ? editorView() : inputView()}</div>${screen === "editor" ? notice : ""}${dialog ? dialogView() : ""}`;
      applyLayout();
      if (busy()) root.querySelectorAll(".ae-header button").forEach(b => b.disabled = true);
      window.lucide?.createIcons({ root, attrs: { "stroke-width": 1.8 } });
      scrolls.forEach(([cls, top, left]) => { const n = [...root.querySelectorAll(scrollSelector)].find(n => n.className === cls); if (n) { n.scrollTop = top; n.scrollLeft = left; } });
      revealSelection();
      const restored = focusKey && root.querySelector(`[data-field="${focusKey}"]`);
      if (restored) { restored.focus({ preventScroll: true }); if (selection?.[0] !== null && /^(textarea|text)$/.test(restored.type)) restored.setSelectionRange(...selection); }
      const modal = root.querySelector("dialog");
      if (modal && root.isConnected) modal.showModal();
      if (!modal && returnFocus) { root.querySelector(`[data-ae="${returnFocus}"]`)?.focus({ preventScroll: true }); returnFocus = ""; }
      // Keep the primary action visible while the materials area scrolls.
      const footer = root.querySelector(".ae-footer");
      if (footer) root.append(footer);
      const video = root.querySelector("video");
      if (video) {
        const mode = video.dataset.preview, b = activeBlock(), shot = b.shots[shotIndex];
        const prefix = b.shots.slice(0, shotIndex).reduce((n, t) => n + shotDuration(t), 0);
        const duration = Math.max(...plan.blocks.map(t => t.end));
        const keepPlayback = playback && playback.src === video.getAttribute("src") && playback.mode === mode && playback.block === video.dataset.block && playback.shot === video.dataset.shot && pendingSeek === null;
        const seekTo = pendingSeek !== null ? pendingSeek : keepPlayback ? playback.at : mode === "full" ? b.start + prefix : mode === "source" ? 0 : shot?.in || 0;
        pendingSeek = null;
        const updatePlayback = () => {
          const seconds = mode === "shot" ? b.start + prefix + Math.max(0, video.currentTime - (shot?.in || 0)) / (shot ? shotRate(shot) : 1) : video.currentTime;
          const clock = root.querySelector("[data-playback-time]"); if (clock) clock.textContent = time(seconds);
          const seek = root.querySelector('[data-field="seek"]'); if (seek) seek.value = seconds;
          const head = root.querySelector(".ae-playhead"); if (head && mode !== "source") head.style.left = `${Math.min(100, Math.max(0, seconds / duration * 100))}%`;
          const caption = root.querySelector("[data-preview-caption]");
          if (caption) {
            const text = captionAt(b, seconds);
            caption.textContent = text;
            caption.hidden = !text;
          }
        };
        video.addEventListener("loadedmetadata", () => {
          video.playbackRate = mode === "shot" && shot ? shotRate(shot) : 1;
          video.currentTime = seekTo;
          if (mode === "source" && Number.isFinite(video.duration)) root.querySelector('[data-field="seek"]').max = video.duration;
          updatePlayback();
          if (keepPlayback && playback.playing && !dialog) void video.play().catch(() => { const target = root.querySelector(".ae-video-error"); if (target) { target.hidden = false; target.textContent = "播放未能继续，请点击播放按钮。" } });
        });
        video.addEventListener("timeupdate", () => { if (mode === "shot" && shot && video.currentTime >= shot.out) video.pause(); updatePlayback(); });
        const updatePlayButton = () => {
          const control = root.querySelector('[data-ae="play"]'); if (!control) return;
          control.setAttribute("aria-label", video.paused ? "播放预览" : "暂停预览");
          control.innerHTML = icon(video.paused ? "play" : "pause");
          window.lucide?.createIcons({ root: control, attrs: { "stroke-width": 1.8 } });
        };
        video.addEventListener("play", updatePlayButton); video.addEventListener("pause", updatePlayButton);
        video.addEventListener("error", () => {
          const target = root.querySelector(".ae-video-error"); if (target) { target.hidden = false; target.textContent = "无法播放这个视频。请检查文件是否仍在原位置，或转码后重新选择。"; }
        });
      }
    }
    function applyLayout() {
      if (screen !== "editor" || !root.isConnected) return;
      const body = root.querySelector(".ae-body"), width = body.clientWidth, height = body.clientHeight;
      const sideBudget = Math.max(0, width - 372);
      let left = layout.hideLeft ? 0 : Math.min(layout.left, sideBudget - (layout.hideRight ? 0 : 240));
      let right = layout.hideRight ? 0 : Math.min(layout.right, sideBudget - left);
      left = Math.max(0, left); right = Math.max(0, right);
      const timeline = Math.max(250, Math.min(layout.timeline ?? Math.round(height * .36), height - 306));
      root.style.setProperty("--ae-left", `${left}px`); root.style.setProperty("--ae-right", `${right}px`); root.style.setProperty("--ae-timeline", `${timeline}px`);
      root.dataset.leftHidden = String(layout.hideLeft); root.dataset.rightHidden = String(layout.hideRight);
      for (const [side, value, min, max] of [["left", left, 200, sideBudget - right], ["right", right, 240, sideBudget - left], ["timeline", timeline, 250, height - 306]]) {
        const divider = root.querySelector(`[data-split="${side}"]`);
        if (divider) { divider.setAttribute("aria-valuenow", Math.round(value)); divider.setAttribute("aria-valuemin", min); divider.setAttribute("aria-valuemax", Math.max(min, Math.round(max))); }
        root.querySelector(`[data-ae="pane:${side}"]`)?.setAttribute("aria-pressed", String(side === "left" ? !layout.hideLeft : !layout.hideRight));
      }
      revealSelection();
    }
    function revealSelection() {
      if (screen !== "editor" || !root.isConnected) return;
      if (!layout.hideLeft) root.querySelector(".ae-document-row.active")?.scrollIntoView({ block: "nearest" });
      if (!layout.hideRight) root.querySelector(".ae-shot.active")?.scrollIntoView({ block: "nearest" });
    }
    function resizePane(side, value) {
      const divider = root.querySelector(`[data-split="${side}"]`);
      layout[side] = Math.max(Number(divider.getAttribute("aria-valuemin")), Math.min(Number(divider.getAttribute("aria-valuemax")), value));
      applyLayout();
    }
    let drag = null, trimDrag = null;
    root.addEventListener("pointerdown", e => {
      const handle = e.target.closest("[data-trim]");
      if (handle && e.button === 0 && !busy()) {
        const [blockIndex, shotIndexValue, side] = handle.dataset.trim.split(",").map((value, index) => index < 2 ? Number(value) : value);
        const block = plan?.blocks[blockIndex], shot = block?.shots[shotIndexValue];
        if (!block || !shot || block.kind !== "narration") return;
        const clips = handle.closest(".ae-track-clips"), baseDuration = shotDuration(shot), baseBlockEnd = block.end;
        trimDrag = { pointer: e.pointerId, blockIndex, shotIndex: shotIndexValue, side, startX: e.clientX, width: clips?.clientWidth || 0, total: Math.max(...plan.blocks.map(b => b.end)), baseShot: copy(shot), baseBlockEnd, baseLater: plan.blocks.slice(blockIndex + 1).map(item => ({ start: item.start, end: item.end })), moved: false, snapshotted: false, baseDuration };
        root.setPointerCapture(e.pointerId); e.preventDefault(); e.stopPropagation(); return;
      }
      const divider = e.target.closest("[data-split]"); if (!divider || e.button !== 0) return;
      const side = divider.dataset.split;
      drag = { side, pointer: e.pointerId, x: e.clientX, y: e.clientY, size: Number(divider.getAttribute("aria-valuenow")) };
      root.setPointerCapture(e.pointerId); root.classList.add("ae-resizing"); divider.focus(); e.preventDefault();
    });
    root.addEventListener("pointermove", e => {
      if (trimDrag && trimDrag.pointer === e.pointerId) {
        const block = plan.blocks[trimDrag.blockIndex], shot = block.shots[trimDrag.shotIndex];
        const delta = trimDrag.width ? (e.clientX - trimDrag.startX) / trimDrag.width * trimDrag.total : 0;
        const rate = shotRate(trimDrag.baseShot), duration = Math.max(.1, trimDrag.baseDuration + delta);
        const source = plan.sources.find(item => item.id === trimDrag.baseShot.sourceId);
        const maxSourceDuration = Number.isFinite(source?.duration) ? source.duration : Number.POSITIVE_INFINITY;
        const maxDuration = Math.max(.1, (maxSourceDuration - trimDrag.baseShot.in) / rate);
        const nextDuration = Math.min(duration, maxDuration);
        if (!trimDrag.snapshotted && Math.abs(nextDuration - trimDrag.baseDuration) > .001) { snapshot("拖拽裁切前"); trimDrag.snapshotted = true; }
        shot.in = trimDrag.baseShot.in; shot.out = trimDrag.baseShot.in + nextDuration * rate; shot.duration = nextDuration; shot.manual = true;
        const nextEnd = block.start + block.shots.reduce((sum, item) => sum + shotDuration(item), 0), shift = nextEnd - trimDrag.baseBlockEnd;
        block.end = nextEnd; block.manual = true; block.needsTiming = Boolean(block.audio?.duration && Math.abs(nextEnd - block.start - block.audio.duration) > 1 / (plan.output?.fps || 30) + .02);
        plan.blocks.slice(trimDrag.blockIndex + 1).forEach((item, index) => { item.start = trimDrag.baseLater[index].start + shift; item.end = trimDrag.baseLater[index].end + shift; });
        plan.previewStale = true; trimDrag.moved = trimDrag.moved || Math.abs(nextDuration - trimDrag.baseDuration) > .001; e.preventDefault(); return;
      }
      if (!drag || drag.pointer !== e.pointerId) return;
      resizePane(drag.side, drag.size + (drag.side === "timeline" ? drag.y - e.clientY : drag.side === "left" ? e.clientX - drag.x : drag.x - e.clientX));
    });
    const stopResize = () => { drag = null; root.classList.remove("ae-resizing"); };
    const stopTrim = () => { if (!trimDrag) return; const changedTrim = trimDrag.moved; trimDrag = null; if (changedTrim) { dirty = true; note("已拖拽调整镜头出点；声音时长不匹配时请按提示继续调整。", false); } else render(); };
    root.addEventListener("pointerup", e => { if (trimDrag?.pointer === e.pointerId) stopTrim(); stopResize(); }); root.addEventListener("pointercancel", e => { if (trimDrag?.pointer === e.pointerId) stopTrim(); stopResize(); }); root.addEventListener("lostpointercapture", e => { if (trimDrag?.pointer === e.pointerId) stopTrim(); stopResize(); });
    function nudgeTrim(handle, direction) {
      const [blockIndex, shotIndexValue] = handle.dataset.trim.split(",").map(Number), fps = Number(plan.output?.fps) || 30;
      const block = plan.blocks[blockIndex], shot = block?.shots[shotIndexValue];
      if (!block || !shot || block.kind !== "narration") return;
      const rate = shotRate(shot), step = direction / fps, source = plan.sources.find(item => item.id === shot.sourceId);
      const nextDuration = Math.max(.1, Math.min((Number.isFinite(source?.duration) ? source.duration - shot.in : Number.POSITIVE_INFINITY) / rate, shotDuration(shot) + step));
      if (Math.abs(nextDuration - shotDuration(shot)) < 1e-6) return;
      snapshot("键盘裁切前");
      shot.out = shot.in + nextDuration * rate; shot.duration = nextDuration; shot.manual = true;
      const oldEnd = block.end; block.end = block.start + block.shots.reduce((sum, item) => sum + shotDuration(item), 0); block.manual = true;
      const shift = block.end - oldEnd;
      plan.blocks.slice(blockIndex + 1).forEach(item => { item.start += shift; item.end += shift; });
      plan.previewStale = true; dirty = true; note("已按一帧调整镜头出点。", false);
    }
    window.addEventListener("resize", applyLayout);
    function seekPreview(seconds) {
      const video = root.querySelector("video"); if (!video || !Number.isFinite(seconds)) return;
      if (video.dataset.preview !== "shot") { video.currentTime = seconds; return; }
      const index = plan.blocks.findIndex(b => seconds >= b.start && seconds < b.end);
      if (index < 0) return;
      selected = index; previewSourceId = "";
      const block = activeBlock(); let offset = seconds - block.start; shotIndex = 0;
      while (shotIndex < block.shots.length - 1 && offset >= shotDuration(block.shots[shotIndex])) { offset -= shotDuration(block.shots[shotIndex]); shotIndex++; }
      const shot = block.shots[shotIndex];
      pendingSeek = shot ? Math.min(shot.out, shot.in + offset * shotRate(shot)) : null;
      render();
    }
    function navigatePreview(key) {
      const video = root.querySelector("video");
      if (!video || video.readyState < 1) return;
      video.pause();
      const fps = Number(plan.output?.fps) || 30;
      const sourceMode = video.dataset.preview === "source";
      const block = activeBlock(), shot = block.shots[shotIndex];
      const prefix = block.shots.slice(0, shotIndex).reduce((sum, item) => sum + shotDuration(item), 0);
      const current = video.dataset.preview === "shot" && shot
        ? block.start + prefix + (video.currentTime - shot.in) / shotRate(shot) : video.currentTime;
      const duration = sourceMode ? video.duration : Math.max(...plan.blocks.map(b => b.end));
      if (!Number.isFinite(duration)) return;
      const last = Math.max(0, duration - 1 / fps);
      const target = key === "Home" ? 0 : key === "End" ? last
        : Math.max(0, Math.min(last, current + (key === "ArrowLeft" ? -1 : 1) / fps));
      seekPreview(target);
      root.querySelector("video")?.dispatchEvent(new Event("timeupdate"));
      root.querySelector(".ae-video-stage")?.focus({ preventScroll: true });
    }
    function updateShuttleState() {
      const target = root.querySelector("[data-shuttle-state]");
      if (!target) return;
      target.textContent = shuttleDirection ? `${shuttleDirection === "j" ? "倒放" : "正放"} ×${shuttleSpeed}` : "";
    }
    function stopShuttle() {
      if (shuttleTimer) { clearInterval(shuttleTimer); shuttleTimer = null; }
      shuttleDirection = ""; shuttleSpeed = 1; updateShuttleState();
    }
    function shuttlePlayback(key) {
      const video = root.querySelector("video");
      if (!video || video.readyState < 1) return;
      if (key === "k") {
        stopShuttle(); video.pause(); video.playbackRate = 1; return;
      }
      const sameDirection = shuttleDirection === key;
      shuttleDirection = key;
      shuttleSpeed = sameDirection ? Math.min(8, shuttleSpeed * 2) : 1;
      if (shuttleTimer) { clearInterval(shuttleTimer); shuttleTimer = null; }
      if (key === "l") {
        video.playbackRate = shuttleSpeed;
        void video.play().catch(() => {});
      } else {
        video.pause(); video.playbackRate = 1;
        const step = 0.05 * shuttleSpeed;
        shuttleTimer = setInterval(() => {
          if (!root.isConnected || video !== root.querySelector("video")) return stopShuttle();
          video.currentTime = Math.max(0, video.currentTime - step);
          if (video.currentTime <= 0) stopShuttle();
        }, 50);
      }
      updateShuttleState();
    }
    async function refreshVoices({ attachCurrent = false } = {}) {
      if (voiceState === "loading") return;
      voiceState = "loading"; voiceError = ""; render();
      try {
        if (!bridge?.request) throw new Error("请在述影客户端中读取声音库。");
        const result = await bridge.request("/auto-edit/status");
        recentJobs = Array.isArray(result?.jobs) ? result.jobs : [];
        if (!Array.isArray(result?.voices)) throw new Error("声音库没有返回有效列表，请刷新声音库。");
        voices = result.voices.filter(v => v.id && v.name && v.path).map(v => ({ id: String(v.id), name: String(v.name), path: String(v.path) }));
        if (!voices.some(v => v.id === form.voiceId)) form.voiceId = "";
        voiceState = "ready";
      } catch (e) { voices = []; voiceState = "error"; voiceError = e.message; }
      render();
      if (attachCurrent && !disposed && !busy() && !dirty && !plan && service?.watchJob) {
        const active = recentJobs.find(saved => ["running", "stopping"].includes(saved.status));
        if (active) try { await openJob(active.id); } catch (e) { note(e.message, true); }
      }
    }
    async function openJob(id) {
      if (!service?.getJob) throw new Error("当前无法读取剪辑任务。");
      if (dirty || textDrafts.size) throw new Error("请先保存当前项目，再打开其他任务。");
      const saved = await service.getJob(id), data = saved.input;
      if (!data?.form && !data?.plan) throw new Error("任务的材料记录不完整。");
      if (data.form) Object.keys(form).forEach(key => { if (Object.hasOwn(data.form, key)) form[key] = copy(data.form[key]); });
      if (saved.result?.plan) { plan = validatePlan(saved.result.plan); screen = "editor"; }
      else { plan = data.plan ? validatePlan(data.plan) : null; screen = plan ? "editor" : "input"; }
      inputsDirty = false; selected = Math.max(0, plan?.blocks.findIndex(b => b.id === data.blockId) ?? 0);
      shotIndex = 0; history = []; redoHistory = []; textDrafts.clear(); batchBlocks.clear(); dialog = ""; job = null;
      if (["running", "stopping"].includes(saved.status)) return run(saved.action, { ...data, watchJobId: saved.id });
      return note(saved.status === "done" ? "已打开这次剪辑结果。" : saved.message);
    }
    async function pick(kind) {
      const textLimitMiB = kind === "open" ? 8 : 2;
      const extensions = kind === "videos" ? ["mp4", "mov", "mkv", "avi", "webm", "m4v"] : kind === "audio" ? ["wav", "mp3", "m4a", "flac", "aac"] : kind === "script" ? ["txt"] : ["json"];
      if (bridge?.selectFiles) {
        const paths = await bridge.selectFiles({ filters: [{ name: kind === "videos" ? "原片视频" : kind === "audio" ? "配音音频" : "文本文件", extensions }] });
        if (!paths?.length) return;
        if (kind === "script" || kind === "open") {
          if (paths.length !== 1) throw new Error("请一次选择一个文案或项目文件。");
          const data = await bridge.readTextFile(paths[0], { maxBytes: textLimitMiB * 1024 * 1024 });
          return importText(kind, data.text);
        }
        acceptFiles(kind, paths.map(path => ({ path, name: nameOf(path) })));
        return;
      }
      const input = document.createElement("input"); input.type = "file"; input.accept = extensions.map(e => `.${e}`).join(","); input.multiple = kind === "videos";
      input.onchange = async () => {
        try {
          const files = [...input.files];
          if (!files.length) return;
          if (["script", "open"].includes(kind)) { if (files[0].size > textLimitMiB * 1024 * 1024) throw new Error(`文件过大，请选择 ${textLimitMiB} MB 以内的${kind === "open" ? "项目" : "文案"}。`); importText(kind, await files[0].text()); }
          else acceptFiles(kind, files.map(file => { const path = URL.createObjectURL(file); blobUrls.add(path); return { path, name: file.name }; }));
        } catch (e) { note(e.message, true); }
      };
      input.click();
    }
    function acceptFiles(kind, files) {
      const pattern = kind === "videos" ? /\.(mp4|mov|mkv|avi|webm|m4v)$/i : /\.(wav|mp3|m4a|flac|aac)$/i;
      if (files.some(f => !pattern.test(f.name))) throw new Error(kind === "videos" ? "请选择支持的视频文件。" : "请选择支持的音频文件。");
      if (plan) inputsDirty = true;
      if (kind === "videos") {
        files.forEach(f => { if (!form.videos.some(v => v.path === f.path || v.name === f.name && v.path.startsWith("blob:"))) form.videos.push({ id: uid(), ...f }); });
      } else {
        if (files.length !== 1) throw new Error("请一次选择一个配音文件。");
        form.audio = files[0];
      }
      note(kind === "videos" ? "原片已添加，可调整集数顺序。" : "配音已导入。");
    }
    function importText(kind, text) {
      if (kind === "script") { if (!String(text).trim()) throw new Error("这份文案没有正文。"); form.script = String(text).replace(/^\uFEFF/, ""); if (plan) inputsDirty = true; note("已作为最终稿导入。"); return; }
      let doc;
      try { doc = JSON.parse(String(text).replace(/^\uFEFF/, "")); }
      catch { throw new Error("这个项目文件无法读取，请选择完整的述影剪辑项目文件。"); }
      if (!doc || doc.type !== "shuying-auto-edit" || doc.schemaVersion !== 1 || !doc.form || typeof doc.form.script !== "string" || !Array.isArray(doc.form.videos)) throw new Error("请选择述影自动剪辑保存的项目文件。");
      const preferences = doc.form.analysisPreferences;
      if (preferences !== undefined && (!preferences || typeof preferences !== "object" || !["auto", "zh-CN", "original"].includes(preferences.language || "auto") || !["story", "action", "dialogue"].includes(preferences.sceneMode || "story") || !["cinematic", "chronological", "fast"].includes(preferences.storyboardMode || "cinematic") || typeof (preferences.assistWords || "") !== "string" || (preferences.assistWords || "").length > 240)) throw new Error("项目的全感知设置不完整。");
      const nextPlan = doc.plan ? validatePlan(doc.plan) : null;
      const nextHistory = Array.isArray(doc.history) ? doc.history.slice(0, 20).map(h => {
        if (!h.id || typeof h.label !== "string" || !h.form || typeof h.form.script !== "string" || !Array.isArray(h.form.videos)) throw new Error("项目的版本记录不完整。");
        return { id: String(h.id), label: h.label, at: String(h.at || ""), form: copy(h.form), plan: validatePlan(h.plan), inputsDirty: Boolean(h.inputsDirty) };
      }) : [];
      if (!doc.form.videos.every(v => v.id && v.path && v.name) || !["library", "audio"].includes(doc.form.voiceMode) || !["none", "highlight"].includes(doc.form.originalMode) || !["auto", "before-first"].includes(doc.form.openingOriginal || "auto") || !Number.isInteger(doc.form.ratio) || doc.form.ratio < 1 || doc.form.ratio > 50) throw new Error("项目材料或声音设置不完整。");
      Object.keys(form).forEach(k => { if (Object.hasOwn(doc.form, k)) form[k] = copy(doc.form[k]); });
      plan = nextPlan; batchBlocks.clear(); redoHistory = []; previewSourceId = ""; inspectorTab = "text"; pendingSeek = null; inputsDirty = Boolean(doc.inputsDirty); textDrafts.clear(); selected = 0; shotIndex = 0; screen = plan ? "editor" : "input"; history = nextHistory; job = null; exportResult = null; dirty = false;
      note(plan ? "剪辑项目已打开。" : "材料项目已打开。");
    }
    async function save() {
      if (textDrafts.size) throw new Error("还有未应用的文字修改，请先点“保存文字修改”。");
      if ([...form.videos, form.audio, ...(plan?.sources || [])].some(v => v?.path?.startsWith("blob:"))) throw new Error("浏览器临时素材不能跨次恢复。请在述影客户端中选择本地素材后保存项目。");
      if (!bridge?.saveTextFile) throw new Error("请在述影客户端中保存剪辑项目。");
      const result = await bridge.saveTextFile({ title: "保存自动剪辑项目", defaultName: `${plan?.title || form.title || "自动剪辑"}.json`, filters: [{ name: "述影剪辑项目", extensions: ["json"] }], content: JSON.stringify({ type: "shuying-auto-edit", schemaVersion: 1, form, plan, history, inputsDirty }, null, 2) });
      if (result?.canceled) return;
      if (!result?.path) throw new Error("未取得项目保存结果，请检查保存位置。");
      dirty = false; note("剪辑项目已保存。");
    }
    async function run(action, extra = {}) {
      if (busy()) return;
      if (textDrafts.size && action !== "generate") throw new Error("请先保存当前文字修改，再继续这项操作。");
      if (inputsDirty && action !== "generate") throw new Error("材料或声音设置已变更，请重新剪辑后再操作当前结果。");
      const observing = Boolean(extra.watchJobId);
      if (observing ? !service?.watchJob : !serviceReady(action)) throw new Error("当前版本尚未接入这项剪辑服务。");
      if (!observing && action === "generate") { const missing = inputErrors(); if (missing.length) { note(missing.join("；"), true); root.querySelector(!form.script.trim() ? "#ae-script" : ".ae-notice")?.focus(); return; } }
      const requestForm = copy(form);
      if (!observing && action === "redub") {
        requestForm.voiceId = activeBlock()?.redubVoiceId ?? form.voiceId;
        if (!voices.some(v => v.id === requestForm.voiceId)) { inspectorTab = "text"; note("请在右侧声音面板选择或添加参考声音，再重配这一段。", true); return; }
      }
      if (!observing && action === "replace_batch") {
        extra = { ...extra, blockIds: extra.blockIds || [...batchBlocks] };
        if (!extra.blockIds.length) throw new Error("请先勾选至少一个解说段落。");
        if (typeof extra.find !== "string" || !extra.find.trim() || typeof extra.replace !== "string" || !extra.replace.trim()) throw new Error("请输入查找文案和替换后的文案。");
      }
      if (!observing && action === "redub_batch") {
        extra = { ...extra, blockIds: extra.blockIds || [...batchBlocks] };
        if (!extra.blockIds.length) throw new Error("请先勾选至少一个解说段落。");
        requestForm.voiceId = extra.voiceId;
        if (!extra.resumeJobId && !voices.some(v => v.id === requestForm.voiceId)) throw new Error("请选择已保存的参考声音，再开始批量重配音。");
      }
      if (!observing && action === "rematch_batch") {
        extra = { ...extra, blockIds: extra.blockIds || [...batchBlocks] };
        if (!extra.blockIds.length) throw new Error("请先勾选至少一个解说段落。");
        if (extra.blockIds.some(id => plan.blocks.find(b => b.id === id)?.needsRedub)) throw new Error("所选段落有文案尚未完成配音，请先重配音。");
      }
      const previousScreen = screen;
      const controller = new AbortController();
      const current = { action, state: "running", stage: 0, phase: "已提交，等待任务响应", progress: null, controller, extra };
      job = current; dialog = ""; error = ""; message = ""; screen = "task"; render();
      try {
        const taskPayload = { form: requestForm, plan: plan ? copy(plan) : null, blockId: activeBlock()?.id, ...extra };
        if (["redub_batch", "rematch_batch"].includes(action)) delete taskPayload.blockId;
        const options = { signal: controller.signal, onProgress(update) {
          if (disposed || job !== current || current.state !== "running") return;
          current.id = String(update.id || current.id || "");
          current.phase = String(update.phase || "等待任务进度");
          current.stage = Math.min(3, Math.max(0, Number(update.stage) || 0));
          current.progress = Number.isFinite(update.progress) ? Math.min(100, Math.max(0, update.progress)) : null;
          current.analysisReceipt = update.analysisReceipt;
          render();
        } };
        const result = observing ? await service.watchJob(extra.watchJobId, options) : await service[action](taskPayload, options);
        if (disposed || job !== current) return;
        if (current.state === "stopping") throw new Error("停止请求尚未确认，请检查任务状态。");
        if (result?.status !== "done") throw new Error("任务尚未返回完成确认，当前项目未被替换。");
        if (action === "export") {
          if (!result?.path) throw new Error("导出任务没有返回可用的文件位置。");
          exportResult = { path: result.path }; screen = "editor";
        } else {
          const next = validatePlan(result?.plan);
          if (action === "redub") {
            for (const b of plan.blocks) {
              const n = next.blocks.find(n => n.id === b.id);
              if (!n || JSON.stringify(n.shots) !== JSON.stringify(b.shots)) throw new Error("配音结果改变了现有镜头，已停止应用。请检查配音任务结果。");
            }
          }
          if (action === "redub_batch") {
            if (next.blocks.length !== plan.blocks.length || next.blocks.some((b, i) => b.id !== plan.blocks[i].id)) throw new Error("批量配音改变了段落数量或顺序，已停止应用。");
            const ids = new Set(extra.blockIds);
            for (let i = 0; i < plan.blocks.length; i++) {
              const before = plan.blocks[i], received = next.blocks[i];
              if (JSON.stringify(received.shots) !== JSON.stringify(before.shots) || received.start !== before.start || received.end !== before.end) throw new Error("批量配音改变了镜头或时间轴，已停止应用。");
              if (!ids.has(before.id) && JSON.stringify(received) !== JSON.stringify(before)) throw new Error("批量配音修改了未选中的段落，已停止应用。");
            }
          }
          if (action === "replace_batch") {
            if (next.blocks.length !== plan.blocks.length || next.blocks.some((b, i) => b.id !== plan.blocks[i].id)) throw new Error("批量替换改变了段落数量或顺序，已停止应用。");
            const ids = new Set(extra.blockIds);
            for (let i = 0; i < plan.blocks.length; i++) {
              const before = plan.blocks[i], received = next.blocks[i];
              if (!ids.has(before.id)) {
                if (JSON.stringify(received) !== JSON.stringify(before)) throw new Error("批量替换修改了未选中的段落，已停止应用。");
                continue;
              }
              const expectedText = before.text.split(extra.find).join(extra.replace);
              if (received.text !== expectedText || !received.needsRedub || JSON.stringify(received.shots) !== JSON.stringify(before.shots) || received.start !== before.start || received.end !== before.end) throw new Error("批量替换结果没有正确标记待重配音或改变了镜头，已停止应用。");
            }
          }
          if (action === "rematch_batch") {
            if (next.blocks.length !== plan.blocks.length || next.blocks.some((b, i) => b.id !== plan.blocks[i].id)) throw new Error("批量换镜改变了段落数量或顺序，已停止应用。");
            const ids = new Set(extra.blockIds);
            let shift = 0;
            for (let i = 0; i < plan.blocks.length; i++) {
              const before = plan.blocks[i], received = next.blocks[i];
              const expectedStart = before.start + shift;
              if (Math.abs(received.start - expectedStart) > 1e-6) throw new Error("批量换镜改变了未选段的时间链，已停止应用。");
              if (!ids.has(before.id)) {
                const expected = copy(before); expected.start = expectedStart; expected.end = before.end + shift;
                if (JSON.stringify(received) !== JSON.stringify(expected)) throw new Error("批量换镜修改了未选中的段落，已停止应用。");
                continue;
              }
              if (received.kind !== before.kind || received.text !== before.text || JSON.stringify(received.audio) !== JSON.stringify(before.audio) || received.needsRedub) throw new Error("批量换镜改变了文案或配音，已停止应用。");
              shift += (received.end - received.start) - (before.end - before.start);
            }
          }
          if (action === "redub" || action === "rematch") {
            if (next.blocks.length !== plan.blocks.length || next.blocks.some((b, i) => b.id !== plan.blocks[i].id)) throw new Error("局部任务改变了段落数量或顺序，已停止应用。");
            if (next.blocks[selected].start !== plan.blocks[selected].start) throw new Error("局部任务改变了当前段落的开始位置，已停止应用。");
            const shift = action === "rematch" ? next.blocks[selected].end - plan.blocks[selected].end : 0;
            for (let i = 0; i < plan.blocks.length; i++) {
              if (i === selected) continue;
              const expected = copy(plan.blocks[i]);
              if (action === "rematch" && i > selected) { expected.start += shift; expected.end += shift; }
              const received = copy(next.blocks[i]);
              if (Math.abs(received.start - expected.start) > 1e-6 || Math.abs(received.end - expected.end) > 1e-6) throw new Error("任务修改了未选中的段落，已停止应用。");
              received.start = expected.start; received.end = expected.end;
              if (JSON.stringify(received) !== JSON.stringify(expected)) throw new Error("任务修改了未选中的段落，已停止应用。");
            }
          }
          snapshot(({ generate: "重新剪辑前", redub: "重配音前", redub_batch: "批量重配音前", replace_batch: "批量替换文案前", rematch: "重新匹配前", rematch_batch: "批量换镜前", retime: "调整时长前", render: "更新预览前" })[action] || "编辑前");
          plan = next; previewSourceId = ""; pendingSeek = null; selected = Math.min(selected, next.blocks.length - 1); shotIndex = 0; dirty = true; screen = "editor"; exportResult = null;
          if (["generate", "redub_batch", "replace_batch", "rematch_batch"].includes(action)) batchBlocks.clear();
          if (action === "generate") inputsDirty = false;
        }
        job = null; note(action === "export" ? "导出完成。" : action === "generate" ? "剪辑计划已生成，可以预览和调整。" : action === "redub_batch" ? "已批量更新所选解说段落，镜头和未选段落保持不变。" : action === "replace_batch" ? "已批量替换文案，所选段落需要重新配音。" : action === "rematch_batch" ? "已批量换镜，未选段落和时间链保持不变。" : "已更新选中的段落。");
      } catch (e) {
        if (disposed || job !== current) return;
        current.state = e.name === "AbortError" && controller.signal.aborted ? "cancelled" : "failed";
        current.error = e.message || "任务未完成。"; current.statusUnknown = Boolean(e.taskStatusUnknown); if (e.jobId) current.id = e.jobId; current.previousScreen = previousScreen; render();
      }
    }
    root.addEventListener("input", e => {
      const key = e.target.dataset.field;
      if (key === "timelineZoom") { timelineZoom = Number(e.target.value); root.querySelector(".ae-timeline-content").style.width = `${timelineZoom}%`; root.querySelector("[data-zoom-label]").textContent = `${timelineZoom}%`; }
      if (Object.hasOwn(form, key)) { form[key] = key === "ratio" ? Number(e.target.value) : e.target.value; if (key === "captionPreset") { const preset = { standard: ["standard", "none"], cinematic: ["standard", "reveal"], impact: ["emphasis", "pop"], highlight: ["emphasis", "pulse"], clean: ["clean", "none"] }[form.captionPreset]; if (preset) { form.captionStyle = preset[0]; form.captionAnimation = preset[1]; } } if (["captionStyle", "captionAnimation"].includes(key)) form.captionPreset = "custom"; dirty = true; if (plan && key === "title") plan.title = form.title; if (plan && key !== "title") inputsDirty = true; }
      if (e.target.dataset.pref) { form.analysisPreferences[e.target.dataset.pref] = e.target.value; dirty = true; if (plan) inputsDirty = true; }
      if (key === "block-text") { if (e.target.value === activeBlock().text) textDrafts.delete(activeBlock().id); else textDrafts.set(activeBlock().id, e.target.value); }
      if (key === "block-voiceId") { snapshot("更换重配声音前"); activeBlock().redubVoiceId = e.target.value; dirty = true; }
      if (key === "block-audio-volume") {
        const block = activeBlock();
        if (!block || !Number.isFinite(Number(e.target.value))) return;
        if (audioMixSnapshotBlock !== block.id) { snapshot("调整声音前"); audioMixSnapshotBlock = block.id; }
        block.audioMix = { ...(block.audioMix || {}), volume: Number(e.target.value) };
        const output = root.querySelector("[data-audio-volume]"); if (output) output.textContent = `${Math.round(Number(e.target.value) * 100)}%`;
        dirty = true; exportResult = null; plan.previewStale = true; delete plan.sequenceReview;
      }
      if (key === "script") root.querySelector("[data-script-count]").textContent = `${form.script.trim().length} 字`;
      if (key === "ratio") root.querySelector("[data-ratio]").textContent = `${form.ratio}%`;
    });
    root.addEventListener("change", e => { if (e.target.dataset.batchBlock !== undefined) { const block = plan?.blocks[Number(e.target.dataset.batchBlock)]; if (block) { if (e.target.checked) batchBlocks.add(block.id); else batchBlocks.delete(block.id); render(); } return; } const field = e.target.dataset.field; if (field === "seek") seekPreview(Number(e.target.value)); if (field === "block-audio-muted") { const block = activeBlock(); if (!block) return; if (audioMixSnapshotBlock !== block.id) { snapshot("调整声音前"); audioMixSnapshotBlock = block.id; } block.audioMix = { ...(block.audioMix || {}), muted: Boolean(e.target.checked) }; audioMixSnapshotBlock = ""; return changed(e.target.checked ? "当前段已静音。" : "当前段已恢复声音。"); } if (field === "block-audio-volume") { audioMixSnapshotBlock = ""; return changed(`当前段音量已设为 ${Math.round(Number(e.target.value) * 100)}%。`); } if (field === "captionPreset") { const preset = { standard: ["standard", "none"], cinematic: ["standard", "reveal"], impact: ["emphasis", "pop"], highlight: ["emphasis", "pulse"], clean: ["clean", "none"] }[form.captionPreset]; if (preset) { root.querySelector('[data-field="captionStyle"]').value = preset[0]; root.querySelector('[data-field="captionAnimation"]').value = preset[1]; } } if (["captionStyle", "captionAnimation"].includes(field)) root.querySelector('[data-field="captionPreset"]').value = "custom"; if (["voiceId", "block-voiceId", "engine"].includes(field)) render(); if (field === "plan-title") { snapshot("更名之前"); plan.title = e.target.value; form.title = e.target.value; dirty = true; render(); } });
    root.addEventListener("cancel", e => { e.preventDefault(); dialog = ""; render(); }, true);
    root.addEventListener("keydown", e => {
      // Preserve typing, native controls, splitter navigation and browser shortcuts.
      const trimHandle = e.target.closest("[data-trim]");
      if (trimHandle && !busy() && (e.key === "ArrowLeft" || e.key === "ArrowRight")) { e.preventDefault(); nudgeTrim(trimHandle, e.key === "ArrowRight" ? 1 : -1); return; }
      const nativeControl = e.target.closest("input, textarea, select, button, a, audio, video, [contenteditable], [data-split], [data-trim]");
      const modal = e.target.closest("dialog") || root.querySelector("dialog[open]");
      // A native modal owns every key except Escape; do not let the workspace
      // interpret navigation keys while a dialog is open.
      if (modal && e.key !== "Escape") return;
      if (screen === "editor" && plan && !modal && !busy() && !nativeControl && !e.isComposing && (e.ctrlKey || e.metaKey) && !e.altKey) {
        if (e.key.toLowerCase() === "z") { e.preventDefault(); e.shiftKey ? redo() : undo(); return; }
        if (e.key.toLowerCase() === "y" && !e.shiftKey) { e.preventDefault(); redo(); return; }
      }
      if (screen === "editor" && plan && !dialog && !modal && !busy() && !nativeControl
          && !e.defaultPrevented && !e.isComposing && !e.ctrlKey && !e.metaKey && !e.altKey && !e.shiftKey) {
        if (e.code === "Space") {
          e.preventDefault();
          if (!e.repeat) root.querySelector('[data-ae="play"]')?.click();
          return;
        }
        if (["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) {
          e.preventDefault(); navigatePreview(e.key); return;
        }
        if (["j", "k", "l"].includes(e.key.toLowerCase())) {
          e.preventDefault(); shuttlePlayback(e.key.toLowerCase()); return;
        }
      }
      const divider = e.target.closest("[data-split]");
      if (divider) {
        const side = divider.dataset.split;
        if (e.key === "Enter" && side !== "timeline") { e.preventDefault(); layout[side === "left" ? "hideLeft" : "hideRight"] = true; applyLayout(); root.querySelector(`[data-ae="pane:${side}"]`).focus(); }
        const positive = side === "left" ? "ArrowRight" : side === "right" ? "ArrowLeft" : "ArrowUp";
        const negative = side === "left" ? "ArrowLeft" : side === "right" ? "ArrowRight" : "ArrowDown";
        if ([positive, negative].includes(e.key)) { e.preventDefault(); resizePane(side, Number(divider.getAttribute("aria-valuenow")) + (e.key === positive ? 10 : -10)); }
      }
      if (dialog && e.key === "Escape") { e.preventDefault(); e.stopPropagation(); dialog = ""; render(); }
    });
    root.addEventListener("click", async e => {
      if (e.target.closest(".ae-video-stage")) root.querySelector(".ae-video-stage")?.focus({ preventScroll: true });
      const reviewSummary = e.target.closest(".ae-review summary");
      if (reviewSummary) requestAnimationFrame(() => reviewSummary.setAttribute("aria-expanded", String(reviewSummary.parentElement.open)));
      const target = e.target.closest("[data-ae]"); if (!target || target.disabled) return;
      e.stopPropagation();
      const [action, arg] = target.dataset.ae.split(":");
      if (busy() && action !== "cancel") return;
      try {
        if (action === "review-moment") {
          const blockId = decodeURIComponent(arg || ""), at = Number(target.dataset.reviewTime), index = plan?.blocks.findIndex(block => block.id === blockId);
          if (!plan || index < 0 || !Number.isFinite(at)) return;
          selected = index; shotIndex = 0; previewSourceId = "";
          const video = root.querySelector("video");
          if (video?.dataset.preview === "shot") {
            seekPreview(at);
          } else {
            render();
            requestAnimationFrame(() => { const next = root.querySelector("video"); if (next) { next.currentTime = at; next.dispatchEvent(new Event("timeupdate")); } root.querySelector(".ae-document-row.active")?.scrollIntoView({ block: "nearest" }); });
          }
          return;
        }
        if (plan && ["voice", "original", "remove", "up", "use-script"].includes(action)) inputsDirty = true;
        if (["videos", "script", "audio", "open"].includes(action)) return await pick(action);
        if (action === "save") return await save();
        if (action === "undo") return undo();
        if (action === "redo") return redo();
        if (action === "apply-batch-redub") return await run("redub_batch", { voiceId: root.querySelector('[name="batchVoiceId"]').value });
        if (action === "apply-batch-replace") return await run("replace_batch", { find: root.querySelector('[name="batchFind"]').value, replace: root.querySelector('[name="batchReplace"]').value });
        if (action === "apply-batch-rematch") return await run("rematch_batch");
        if (["generate", "redub", "redub_batch", "replace_batch", "rematch", "rematch_batch", "retime", "render"].includes(action)) return await run(action);
        if (action === "cancel") { job.state = "stopping"; job.phase = "已请求停止，等待任务确认"; job.controller.abort(); render(); return; }
        if (action === "retry") return await run(job.action, job.extra);
        if (action === "resume") return await run(job.action, { ...job.extra, resumeJobId: job.id });
        if (action === "back") { screen = job.previousScreen === "editor" && plan ? "editor" : "input"; job = null; error = ""; }
        if (action === "input") screen = "input";
        if (action === "editor" && plan) screen = "editor";
        if (action === "voice") form.voiceMode = arg;
        if (action === "original") {
          form.originalMode = arg;
          if (arg === "none") form.openingOriginal = "auto";
        }
        if (action === "remove") form.videos.splice(Number(arg), 1);
        if (action === "up" && Number(arg) > 0) { const i = Number(arg); [form.videos[i - 1], form.videos[i]] = [form.videos[i], form.videos[i - 1]]; }
        if (action === "paste-script") {
          const text = bridge?.readClipboardText ? await bridge.readClipboardText() : await navigator.clipboard.readText();
          return importText("script", text);
        }
        if (action === "import-voice" || action === "import-redub-voice") {
          const target = action === "import-redub-voice" ? activeBlock() : null;
          if (!service?.importVoice || !bridge?.selectFiles) throw new Error("请在述影客户端中添加参考声音。");
          const paths = await bridge.selectFiles({ filters: [{ name: "参考声音", extensions: ["wav", "mp3", "m4a", "flac"] }] });
          if (!paths?.length) return;
          if (paths.length !== 1) throw new Error("请一次添加一个参考声音。");
          const voice = await service.importVoice(paths[0], nameOf(paths[0]));
          if (target) {
            if (!plan?.blocks.includes(target)) throw new Error("参考声音已添加，请在当前项目中重新选择它。");
            snapshot("添加重配声音前"); target.redubVoiceId = voice.id; dirty = true;
          } else {
            form.voiceId = voice.id;
            if (plan) inputsDirty = true;
          }
          await refreshVoices();
          return note("参考声音已加入本剪辑声音库。");
        }
        if (action === "recent") { await refreshVoices(); dialog = "recent"; returnFocus = "recent"; }
        if (action === "job") {
          return await openJob(arg);
        }
        if (action === "refresh-voices") return await refreshVoices();
        if (action === "pane") { const key = arg === "left" ? "hideLeft" : "hideRight"; layout[key] = !layout[key]; applyLayout(); return; }
        if (action === "reset-layout") { Object.assign(layout, { left: 280, right: 280, timeline: null, hideLeft: false, hideRight: false }); applyLayout(); return; }
        if (action === "shelf") shelfTab = arg;
        if (action === "inspector") inspectorTab = arg;
        if (action === "source") previewSourceId = arg;
        if (action === "block") { selected = Number(arg); shotIndex = 0; previewSourceId = ""; selectionKind = "video"; }
        if (action === "clip") { [selected, shotIndex] = arg.split(",").map(Number); previewSourceId = ""; selectionKind = "video"; inspectorTab = "shots"; layout.hideRight = false; }
        if (action === "track") { const [kind, index] = arg.split(","); selected = Number(index); shotIndex = 0; previewSourceId = ""; selectionKind = kind; if (kind === "subtitle") { shelfTab = "script"; layout.hideLeft = false; } else { inspectorTab = "text"; layout.hideRight = false; } }
        if (action === "previous" || action === "next") { selected = Math.max(0, Math.min(plan.blocks.length - 1, selected + (action === "previous" ? -1 : 1))); shotIndex = 0; previewSourceId = ""; }
        if (action === "play") { const v = root.querySelector("video"); if (!v) return; stopShuttle(); v.playbackRate = v.dataset.preview === "shot" && activeBlock()?.shots[shotIndex] ? shotRate(activeBlock().shots[shotIndex]) : 1; if (v.paused) await v.play(); else v.pause(); return; }
        if (action === "fullscreen") { await root.querySelector("video")?.requestFullscreen(); return; }
        if (action === "fit") { timelineZoom = 100; root.querySelector(".ae-timeline-content").style.width = "100%"; root.querySelector('[data-field="timelineZoom"]').value = 100; root.querySelector("[data-zoom-label]").textContent = "100%"; root.querySelector(".ae-timeline-scroll").scrollLeft = 0; return; }
        if (action === "shot") { shotIndex = Number(arg); previewSourceId = ""; selectionKind = "video"; }
        if (["replace", "history", "shortcuts", "export", "redub-batch", "replace-batch", "rematch-batch"].includes(action)) {
          dialog = action; returnFocus = action;
          if (action === "history") { render(); await refreshVoices(); }
        }
        if (action === "close") dialog = "";
        if (action === "apply-text") {
          const text = root.querySelector('[data-field="block-text"]').value.trim();
          if (!text) throw new Error("字幕或文案不能为空。");
          if (text === activeBlock().text) { textDrafts.delete(activeBlock().id); return note("文字没有变化。"); }
          snapshot("修改文字前");
          const block = activeBlock();
          if (block.kind === "narration" && !Object.hasOwn(block, "pictureText")) block.pictureText = block.text;
          block.text = text;
          if (block.kind === "original" && block.subtitleText !== "") block.subtitleText = text;
          delete block.captions;
          delete block.captionSource;
          textDrafts.delete(block.id); block.manual = true; block.needsRedub = block.kind === "narration";
          return changed("文字已保存到当前项目。");
        }
        if (action === "apply-shot") {
          const modal = root.querySelector("dialog"), start = Number(modal.querySelector('[name="in"]').value), end = Number(modal.querySelector('[name="out"]').value), sourceId = modal.querySelector('[name="sourceId"]').value, transitionIn = modal.querySelector('[name="transitionIn"]').value;
          const source = plan.sources.find(s => s.id === sourceId);
          if (!source || !Number.isFinite(start) || !Number.isFinite(end) || start < 0 || end <= start || source.duration && end > source.duration) throw new Error("请填写有效的原片起止时间，出点必须晚于入点且不能超出原片。");
          const b = activeBlock(), current = b.shots[shotIndex] || {};
          const nextShot = { ...current, sourceId, in: start, out: end, transitionIn };
          if (transitionIn === "dissolve" && !dissolveAllowed(plan, selected, shotIndex, nextShot)) throw new Error("叠化只能用于已核实的解说场景转换；请保留硬切或先由自动剪辑确认场景转换。");
          snapshot("调整镜头前");
          b.shots[shotIndex] = { ...current, ...nextShot, id: current.id || uid(), duration: current.duration ?? (end - start), manual: true, evidence: "用户手动选择" }; b.manual = true; dialog = ""; return changed(transitionIn === "dissolve" ? "镜头已更新，叠化设置和人工调整已保留。" : "镜头已更新，人工调整已保留。");
        }
        if (action === "restore") {
          const entry = history.find(h => h.id === arg); if (!entry) return;
          snapshot("恢复版本前"); plan = copy(entry.plan); inspectorTab = "text"; previewSourceId = ""; inputsDirty = Boolean(entry.inputsDirty); textDrafts.clear(); Object.keys(form).forEach(k => { if (Object.hasOwn(entry.form, k)) form[k] = copy(entry.form[k]); }); selected = Math.min(selected, plan.blocks.length - 1); shotIndex = 0; dirty = true; exportResult = null; dialog = ""; return note("已恢复所选版本。");
        }
        if (action === "export" && arg) return await run("export", { format: arg });
        if (action === "open-export") { if (!bridge?.openPath) throw new Error("请在述影客户端中打开导出文件。"); const result = await bridge.openPath(exportResult.path); if (typeof result === "string" && result) throw new Error(result); return; }
        error = ""; render();
      } catch (e) {
        const modalError = root.querySelector(".ae-dialog-error");
        if (modalError && dialog) modalError.textContent = e.message;
        else note(e.message || "操作未完成，请检查当前材料。", true);
      }
    });
    root.addEventListener("dragover", e => { if (e.target.closest("[data-drop]") && !busy()) { e.preventDefault(); e.stopPropagation(); e.dataTransfer.dropEffect = "copy"; } });
    root.addEventListener("drop", e => {
      if (!e.target.closest("[data-drop]") || busy()) return;
      e.preventDefault(); e.stopPropagation();
      try { acceptFiles("videos", [...e.dataTransfer.files].map(file => { const nativePath = bridge?.getPathForFile?.(file); const path = nativePath || URL.createObjectURL(file); if (!nativePath) blobUrls.add(path); return { name: file.name, path }; })); } catch (error) { note(error.message, true); }
    });
    render();
    return { element: root, mount(parent) { parent.append(root); applyLayout(); const modal = root.querySelector("dialog"); if (modal) { modal.close(); modal.showModal(); } if (voiceState === "idle") void refreshVoices({ attachCurrent: true }); }, pause() { stopShuttle(); root.querySelectorAll("video,audio").forEach(m => m.pause()); }, dispose() { disposed = true; stopShuttle(); window.removeEventListener("resize", applyLayout); root.querySelectorAll("video,audio").forEach(m => m.pause()); job?.controller?.abort("detached"); blobUrls.forEach(url => URL.revokeObjectURL(url)); root.remove(); } };
  };
})();


