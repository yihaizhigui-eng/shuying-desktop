/* The auto-edit workspace talks only to its own endpoints. */
(() => {
  "use strict";
  window.createAutoEditService = function (bridge) {
    if (!bridge?.request) return null;
    const request = (route, body) => bridge.request(`/auto-edit${route}`, body === undefined ? {} : { method: "POST", body });
    const stages = { starting: 0, voice: 1, analysis: 1, planning: 2, render: 3 };
    async function execute(action, payload, { signal, onProgress = () => {} } = {}) {
      if (signal?.aborted) throw new DOMException("任务已停止。", "AbortError");
      // A resume is a new server-side execution based on the old request. The
      // returned id must be the id we poll; polling the interrupted id leaves the
      // UI stuck forever even though the replacement worker is running.
      const state = await request("/jobs", { action, payload });
      return observe(state, { signal, onProgress });
    }
    async function observe(state, { signal, onProgress = () => {} } = {}) {
      const id = state.id;
      if (!id) throw new Error("没有取得剪辑任务编号，当前项目保持原样。");
      let stopping = null, stopError = null;
      const stop = () => {
        if (signal?.reason === "detached") return;
        if (!stopping) stopping = request(`/jobs/${id}/cancel`, {}).catch(error => { stopError = error; });
      };
      signal?.addEventListener("abort", stop, { once: true });
      if (signal?.aborted) stop();
      try {
        while (true) {
          if (signal?.aborted && signal.reason === "detached") throw new DOMException("已离开任务页面。", "AbortError");
          if (stopError) throw stopError;
          onProgress({ id, phase: state.message, stage: stages[state.stage] ?? 0,
            progress: state.status === "done" ? 100 : null, analysisReceipt: state.analysisReceipt });
          if (state.status === "done") {
            if (signal?.aborted) throw new Error("停止前任务已完成，可在“最近任务”中打开结果。");
            if (!state.result) throw new Error("剪辑任务已结束，但没有可读取的结果。");
            return state.result;
          }
          if (state.status === "cancelled") throw new DOMException(state.message, "AbortError");
          if (["failed", "interrupted"].includes(state.status)) throw new Error(state.message);
          if (!["running", "stopping"].includes(state.status)) throw new Error("剪辑任务状态无法识别。");
          await new Promise(resolve => setTimeout(resolve, 450));
          state = await request(`/jobs/${id}`);
        }
      } catch (error) {
        if (["running", "stopping"].includes(state.status)) { error.taskStatusUnknown = true; error.jobId = id; }
        throw error;
      } finally {
        signal?.removeEventListener("abort", stop);
        if (stopping) await stopping;
      }
    }
    return {
      status: () => request("/status"),
      getJob: id => request(`/jobs/${encodeURIComponent(id)}?includeInput=1`),
      watchJob: async (id, options) => observe(await request(`/jobs/${encodeURIComponent(id)}`), options),
      importVoice: (path, name) => request("/voices", { path, name }),
      ...Object.fromEntries(["generate", "redub", "redub_batch", "replace_batch", "rematch", "rematch_batch", "retime", "render", "export"].map(action => [action, (payload, options) => execute(action, payload, options)])),
    };
  };
})();
