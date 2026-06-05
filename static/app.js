/**
 * @fileoverview Rag4Mac Web 聊天界面。
 * @description 会话管理、SSE 流式对话、Markdown 渲染、参考资料面板、UI 状态持久化。
 */

/**
 * localStorage 中的 UI 折叠状态。
 * @typedef {Object} UiState
 * @property {boolean} [historyCollapsed] 历史面板是否折叠
 * @property {boolean} [sourcesCollapsed] 来源面板是否折叠
 */

/**
 * 单条聊天消息。
 * @typedef {Object} ChatMessage
 * @property {'user'|'assistant'} role 角色
 * @property {string} content 正文
 * @property {number} [createdAt] Unix 毫秒时间戳
 */

/**
 * 会话对象（与 /api/sessions 响应一致）。
 * @typedef {Object} Session
 * @property {string} id 会话 ID
 * @property {string} title 列表标题
 * @property {number} createdAt 创建时间（毫秒）
 * @property {number} updatedAt 最后更新时间（毫秒）
 * @property {number} [messageCount] 消息条数
 * @property {ChatMessage[]} [messages] 消息列表
 * @property {SourceItem[]} [lastSources] 最近一轮来源
 */

/**
 * 参考资料卡片数据（SSE sources 事件 items 元素）。
 * @typedef {Object} SourceItem
 * @property {number} index 序号
 * @property {number} distance 相关度（cosine 距离）
 * @property {string} entry_type content | filename_index
 * @property {string} match_type vector | keyword | both
 * @property {string} match_label 展示用标签
 * @property {string[]} matched_keywords 命中的索引词
 * @property {string} source_path 课程内相对路径
 * @property {string} preview 正文预览
 */

/**
 * 单轮对话耗时（SSE done.timing）。
 * @typedef {Object} TimingInfo
 * @property {number} [retrieve_ms] 检索耗时
 * @property {number} [llm_ms] 生成耗时
 * @property {number} [total_ms] 总耗时
 * @property {boolean} [retrieve_skipped] 是否跳过检索
 */

/**
 * createMessage 创建的 DOM 引用。
 * @typedef {Object} MessageRefs
 * @property {HTMLElement} wrap 消息根节点
 * @property {HTMLElement} contentEl 正文容器
 * @property {HTMLElement} body 消息体
 * @property {HTMLElement} meta meta 行
 * @property {HTMLElement} timingEl 流式计时行
 */

/**
 * createMessage 可选参数。
 * @typedef {Object} CreateMessageOptions
 * @property {number} [createdAt] 用户消息时间戳（毫秒）
 * @property {string} [metaLabel] 助手 meta 文案
 */

/**
 * renderSources 可选参数。
 * @typedef {Object} SourcesMeta
 * @property {string[]} [keywords] 混合检索抽取的索引词
 */

/**
 * API 历史消息 payload 元素。
 * @typedef {Object} ApiHistoryMessage
 * @property {string} role user | assistant
 * @property {string} content 正文
 */


const UI_KEY = "rag4mac_ui";

const appEl = document.getElementById("app");
const chatEl = document.getElementById("chat");
const scrollBottomBtn = document.getElementById("scroll-bottom-btn");
const sourcesEl = document.getElementById("sources");
const historyListEl = document.getElementById("history-list");
const inputEl = document.getElementById("question-input");
const sendBtn = document.getElementById("send-btn");
const newChatBtn = document.getElementById("new-chat-btn");
const statusEl = document.getElementById("status-bar");
const subtitleEl = document.getElementById("app-subtitle");
const toggleSourcesBtn = document.getElementById("toggle-sources-btn");
const closeSourcesBtn = document.getElementById("close-sources-btn");
const collapseHistoryBtn = document.getElementById("collapse-history-btn");
const expandHistoryBtn = document.getElementById("expand-history-btn");

let sessions = [];
let currentSessionId = null;
let isStreaming = false;
let autoScrollEnabled = true;
let lastScrollTop = 0;

const SCROLL_THRESHOLD = 96;

const suggestions = [
  "RAG 的工作原理是什么？",
  "什么是向量数据库？",
  "Embedding 和向量检索有什么区别？",
];

marked.setOptions({
  breaks: true,
  gfm: true,
  /**
   * marked 代码块语法高亮回调。
   * @param {string} code - 代码文本
   * @param {string} lang - 语言标识
   * @return {string} 高亮后的 HTML 字符串
   */
  highlight(code, lang) {
    if (lang && hljs.getLanguage(lang)) {
      return hljs.highlight(code, { language: lang }).value;
    }
    return hljs.highlightAuto(code).value;
  },
});

marked.use({
  renderer: {
    /**
     * 自定义 Markdown 链接渲染，新窗口打开并添加安全 rel 属性。
     * @param {Object} options marked 链接 token
     * @param {string} options.href 链接地址
     * @param {string} [options.title] title 属性
     * @param {Array} options.tokens 内联子 token
     * @return {string} anchor HTML
     */
    link({ href, title, tokens }) {
      const text = this.parser.parseInline(tokens);
      const titleAttr = title ? ` title="${title}"` : "";
      return `<a href="${href}"${titleAttr} target="_blank" rel="noopener noreferrer">${text}</a>`;
    },
  },
});

/**
 * 从 localStorage 读取 UI 折叠状态。
 * @return {UiState}
 */
function loadUiState() {
  try {
    return JSON.parse(localStorage.getItem(UI_KEY) || "{}");
  } catch {
    return {};
  }
}

/**
 * 将当前历史与来源面板的折叠状态写入 localStorage。
 */
function saveUiState() {
  localStorage.setItem(
    UI_KEY,
    JSON.stringify({
      historyCollapsed: appEl.classList.contains("history-collapsed"),
      sourcesCollapsed: appEl.classList.contains("sources-collapsed"),
    })
  );
}

/**
 * 根据本地保存的状态恢复历史与来源面板的折叠样式。
 */
function applyUiState() {
  const ui = loadUiState();
  appEl.classList.toggle("history-collapsed", !!ui.historyCollapsed);
  appEl.classList.toggle("sources-collapsed", !!ui.sourcesCollapsed);
  updateSourcesBtnText();
}

/**
 * 根据来源面板是否折叠更新切换按钮文案。
 */
function updateSourcesBtnText() {
  const collapsed = appEl.classList.contains("sources-collapsed");
  toggleSourcesBtn.textContent = collapsed ? "展开来源" : "收起来源";
}

/**
 * 折叠或展开左侧历史会话面板。
 * @param {boolean} collapsed - 是否折叠
 */
function toggleHistoryPanel(collapsed) {
  appEl.classList.toggle("history-collapsed", collapsed);
  saveUiState();
}

/**
 * 折叠或展开右侧参考资料面板。
 * @param {boolean} collapsed - 是否折叠
 */
function toggleSourcesPanel(collapsed) {
  appEl.classList.toggle("sources-collapsed", collapsed);
  updateSourcesBtnText();
  saveUiState();
}

/**
 * 从服务端拉取会话列表并规范化消息与来源字段。
 * @return {Promise<Session[]>}
 */
async function fetchSessionList() {
  const res = await fetch("/api/sessions");
  if (!res.ok) return [];
  const items = await res.json();
  return items.map((s) => ({
    ...s,
    messages: s.messages || [],
    lastSources: s.lastSources || [],
  }));
}

/**
 * 获取当前选中的会话对象。
 * @return {Session|null}
 */
function getCurrentSession() {
  return sessions.find((s) => s.id === currentSessionId) || null;
}

/**
 * 生成会话在列表中显示的标题（优先标题字段，否则取首条用户消息摘要）。
 * @param {Session} session
 * @return {string} 显示用标题
 */
function sessionTitle(session) {
  if (session.title && session.title !== "新对话") return session.title;
  const firstUser = (session.messages || []).find((m) => m.role === "user");
  if (!firstUser) return "新对话";
  const text = firstUser.content.trim();
  return text.length > 36 ? `${text.slice(0, 36)}…` : text;
}

/**
 * 获取会话的消息条数。
 * @param {Session} session
 * @return {number} 消息数量
 */
function messageCount(session) {
  return session.messageCount ?? (session.messages || []).length;
}

/**
 * 将时间戳格式化为历史列表用短日期或当天时分。
 * @param {number} ts - 毫秒时间戳
 * @return {string} 当天显示时分，否则显示月日
 */
function formatTime(ts) {
  const d = new Date(ts);
  const now = new Date();
  const sameDay =
    d.getFullYear() === now.getFullYear() &&
    d.getMonth() === now.getMonth() &&
    d.getDate() === now.getDate();
  if (sameDay) {
    return d.toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" });
  }
  return d.toLocaleDateString("zh-CN", { month: "short", day: "numeric" });
}

/**
 * 将时间戳格式化为完整日期时间字符串。
 * @param {number} ts - 毫秒时间戳
 * @return {string} YYYY-MM-DD HH:mm:ss 格式字符串
 */
function formatDateTime(ts) {
  const d = new Date(ts);
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  const h = String(d.getHours()).padStart(2, "0");
  const min = String(d.getMinutes()).padStart(2, "0");
  const s = String(d.getSeconds()).padStart(2, "0");
  return `${y}-${m}-${day} ${h}:${min}:${s}`;
}

/**
 * 将毫秒转为易读的秒数字符串。
 * @param {number} ms - 毫秒数
 * @return {string} 如 "1.2s" 或 "12s"
 */
function formatSec(ms) {
  const sec = ms / 1000;
  return sec >= 10 ? `${Math.round(sec)}s` : `${sec.toFixed(1)}s`;
}

/**
 * 拼接模式标签与检索、生成、总耗时摘要。
 * @param {string} label - 模式或助手标签
 * @param {TimingInfo} timing
 * @return {string} 带耗时信息的摘要文本
 */
function formatTimingSummary(label, timing) {
  if (!timing) return label;
  const parts = [label];
  if (!timing.retrieve_skipped && timing.retrieve_ms > 0) {
    parts.push(`检索 ${formatSec(timing.retrieve_ms)}`);
  }
  if (timing.llm_ms > 0) {
    parts.push(`生成 ${formatSec(timing.llm_ms)}`);
  }
  if (timing.total_ms > 0) {
    parts.push(`总计 ${formatSec(timing.total_ms)}`);
  }
  return parts.join(" · ");
}

let phaseTimer = null;
let phaseTimerStart = 0;
let phaseTimerLabel = "";
let phaseTimerTarget = null;

/**
 * 停止阶段计时器并清空目标元素引用。
 */
function stopPhaseTimer() {
  if (phaseTimer) {
    clearInterval(phaseTimer);
    phaseTimer = null;
  }
  phaseTimerTarget = null;
}

/**
 * 启动阶段计时，周期性更新状态栏与可选消息内计时元素。
 * @param {string} label - 阶段提示前缀
 * @param {HTMLElement|null} [timingEl=null] - 显示计时的 DOM 元素
 */
function startPhaseTimer(label, timingEl = null) {
  stopPhaseTimer();
  phaseTimerLabel = label;
  phaseTimerStart = performance.now();
  phaseTimerTarget = timingEl;
  const tick = () => {
    const elapsed = ((performance.now() - phaseTimerStart) / 1000).toFixed(1);
    const text = `${phaseTimerLabel} ${elapsed}s`;
    setStatus(text);
    if (phaseTimerTarget) {
      phaseTimerTarget.textContent = text;
    }
  };
  tick();
  phaseTimer = setInterval(tick, 100);
}

/**
 * 根据 sessions 渲染左侧历史会话列表（含删除与切换）。
 */
function renderHistoryList() {
  if (!sessions.length) {
    historyListEl.innerHTML = '<div class="history-empty">暂无历史<br>开始提问后会自动保存</div>';
    return;
  }

  const sorted = [...sessions].sort((a, b) => b.updatedAt - a.updatedAt);
  historyListEl.innerHTML = "";

  sorted.forEach((session) => {
    const item = document.createElement("div");
    item.className = "history-item" + (session.id === currentSessionId ? " active" : "");

    const title = document.createElement("div");
    title.className = "history-item-title";
    title.textContent = sessionTitle(session);

    const meta = document.createElement("div");
    meta.className = "history-item-meta";
    meta.textContent = `${formatTime(session.updatedAt)} · ${messageCount(session)} 条`;

    const del = document.createElement("button");
    del.className = "history-delete";
    del.type = "button";
    del.title = "删除";
    del.textContent = "×";
    del.addEventListener("click", (e) => {
      e.stopPropagation();
      deleteSession(session.id);
    });

    item.appendChild(title);
    item.appendChild(meta);
    item.appendChild(del);
    item.addEventListener("click", () => loadSession(session.id));
    historyListEl.appendChild(item);
  });
}

/**
 * 用服务端返回的会话数据合并本地列表并刷新历史 UI。
 * @param {Session} saved
 */
function applySessionFromServer(saved) {
  if (!saved) return;
  const idx = sessions.findIndex((s) => s.id === saved.id);
  const merged = {
    ...saved,
    messageCount: (saved.messages || []).length,
  };
  if (idx >= 0) {
    sessions[idx] = merged;
  } else {
    sessions.unshift(merged);
  }
  renderHistoryList();
}

/**
 * 请求 API 创建新会话并设为当前会话。
 * @return {Promise<Session>}
 */
async function createSession() {
  const res = await fetch("/api/sessions", { method: "POST" });
  if (!res.ok) throw new Error("创建会话失败");
  const session = await res.json();
  sessions.unshift(session);
  currentSessionId = session.id;
  renderHistoryList();
  return session;
}

/**
 * 确保存在有效当前会话，否则创建新会话。
 * @return {Promise<Session>}
 */
async function ensureSession() {
  if (!currentSessionId || !getCurrentSession()) {
    return createSession();
  }
  return getCurrentSession();
}

/**
 * 删除指定会话；若删当前会话则加载其他会话或开启新对话。
 * @param {string} id - 会话 ID
 */
async function deleteSession(id) {
  await fetch(`/api/sessions/${encodeURIComponent(id)}`, { method: "DELETE" });
  sessions = sessions.filter((s) => s.id !== id);
  if (currentSessionId === id) {
    if (sessions.length) {
      await loadSession(sessions[0].id);
    } else {
      currentSessionId = null;
      newChat();
    }
  } else {
    renderHistoryList();
  }
}

/**
 * 加载应用配置并更新页面标题与副标题。
 */
async function loadConfig() {
  const res = await fetch("/api/config");
  const cfg = await res.json();
  document.title = cfg.title;
  document.getElementById("app-title").textContent = cfg.title;
  subtitleEl.textContent = `${cfg.chat_model} · ${cfg.embed_model}`;
}

/**
 * 更新底部状态栏文本。
 * @param {string} text - 状态文案，空则清空
 */
function setStatus(text) {
  statusEl.textContent = text || "";
}

/**
 * 根据内容自动调整输入框高度（上限 160px）。
 */
function autoResize() {
  inputEl.style.height = "auto";
  inputEl.style.height = `${Math.min(inputEl.scrollHeight, 160)}px`;
}

/**
 * 判断聊天区滚动位置是否接近底部。
 * @return {boolean} 距底部小于阈值时为 true
 */
function isNearBottom() {
  const { scrollTop, scrollHeight, clientHeight } = chatEl;
  return scrollHeight - scrollTop - clientHeight < SCROLL_THRESHOLD;
}

/**
 * 根据自动滚动与流式状态显示或隐藏「回到底部」按钮。
 */
function updateScrollBottomBtn() {
  if (!scrollBottomBtn) return;
  const show = !autoScrollEnabled && isStreaming;
  scrollBottomBtn.classList.toggle("hidden", !show);
}

/**
 * 将聊天区滚动到底部；可选强制开启自动滚动。
 * @param {boolean} [force=false] - 为 true 时忽略 autoScrollEnabled 并重新启用
 */
function scrollToBottom(force = false) {
  if (!force && !autoScrollEnabled) return;
  chatEl.scrollTop = chatEl.scrollHeight;
  lastScrollTop = chatEl.scrollTop;
  if (force) {
    autoScrollEnabled = true;
    updateScrollBottomBtn();
  }
}

/**
 * 用户主动滚动时，若不在底部则关闭自动贴底。
 */
function onUserScrollIntent() {
  if (!isNearBottom()) {
    autoScrollEnabled = false;
    updateScrollBottomBtn();
  }
}

/**
 * 绑定滚动、滚轮、触摸与指针事件以维护 autoScrollEnabled。
 */
function bindChatScrollGuards() {
  chatEl.addEventListener(
    "scroll",
    () => {
      const current = chatEl.scrollTop;
      if (current < lastScrollTop - 2) {
        autoScrollEnabled = false;
      } else if (isNearBottom()) {
        autoScrollEnabled = true;
      }
      lastScrollTop = current;
      updateScrollBottomBtn();
    },
    { passive: true }
  );

  chatEl.addEventListener(
    "wheel",
    (e) => {
      if (e.deltaY < 0) autoScrollEnabled = false;
      else if (isNearBottom()) autoScrollEnabled = true;
      updateScrollBottomBtn();
    },
    { passive: true }
  );

  chatEl.addEventListener(
    "touchmove",
    () => {
      onUserScrollIntent();
    },
    { passive: true }
  );

  chatEl.addEventListener("pointerdown", () => {
    onUserScrollIntent();
  });
}

/**
 * 将 Markdown 文本解析为 HTML。
 * @param {string} text - Markdown 源文本
 * @return {string} HTML 字符串
 */
function renderMarkdown(text) {
  return marked.parse(text);
}

/**
 * 对容器内 pre code 块执行 highlight.js 高亮。
 * @param {HTMLElement} container - 包含代码块的 DOM 容器
 */
function highlightCode(container) {
  container.querySelectorAll("pre code").forEach((block) => {
    hljs.highlightElement(block);
  });
}

/**
 * 在聊天区创建一条用户或助手消息 DOM。
 * @param {string} role - "user" 或 "assistant"
 * @param {string} [content=""] - 消息正文
 * @param {boolean} [streaming=false] - 是否为流式进行中
 * @param {CreateMessageOptions} [options]
 * @return {MessageRefs}
 */
function createMessage(role, content = "", streaming = false, options = {}) {
  const welcome = document.getElementById("welcome");
  if (welcome) welcome.remove();

  const wrap = document.createElement("div");
  wrap.className = `message ${role}`;

  const avatar = document.createElement("div");
  avatar.className = `avatar ${role}`;
  avatar.textContent = role === "user" ? "你" : "AI";

  const body = document.createElement("div");
  body.className = "message-body" + (streaming ? " streaming" : "");

  const meta = document.createElement("div");
  meta.className = "message-meta";
  meta.dataset.role = role;
  if (role === "user") {
    const ts = options.createdAt || Date.now();
    meta.textContent = `你 · ${formatDateTime(ts)}`;
    wrap.dataset.createdAt = String(ts);
  } else {
    meta.textContent = options.metaLabel || "课程助手";
  }

  const timingEl = document.createElement("div");
  timingEl.className = "message-timing hidden";

  const contentEl = document.createElement("div");
  contentEl.className = "content";
  if (role === "user") {
    contentEl.textContent = content;
  } else if (content) {
    contentEl.innerHTML = renderMarkdown(content);
    highlightCode(contentEl);
  }

  body.appendChild(meta);
  body.appendChild(timingEl);
  body.appendChild(contentEl);
  wrap.appendChild(avatar);
  wrap.appendChild(body);
  chatEl.appendChild(wrap);
  scrollToBottom(true);

  return { wrap, contentEl, body, meta, timingEl };
}

/**
 * 更新助手消息内容与流式状态，保持用户滚动位置策略。
 * @param {MessageRefs} msg
 * @param {string} text - 最新 Markdown 正文
 * @param {boolean} [done=false] - 流式是否结束（结束时高亮代码）
 */
function updateAssistantMessage(msg, text, done = false) {
  const prevScrollTop = chatEl.scrollTop;
  msg.contentEl.innerHTML = renderMarkdown(text);
  if (done) {
    msg.body.classList.remove("streaming");
    highlightCode(msg.contentEl);
  }
  if (autoScrollEnabled) {
    scrollToBottom();
  } else {
    chatEl.scrollTop = prevScrollTop;
    lastScrollTop = prevScrollTop;
  }
}

/**
 * 从来源项的 matched_keywords 去重提取关键词列表。
 * @param {SourceItem[]} items
 * @return {string[]} 去重后的关键词
 */
function deriveKeywordsFromSources(items) {
  const seen = new Set();
  const keywords = [];
  for (const item of items || []) {
    for (const kw of item.matched_keywords || []) {
      if (!seen.has(kw)) {
        seen.add(kw);
        keywords.push(kw);
      }
    }
  }
  return keywords;
}

/**
 * 转义文本后对关键词做 mark 高亮（长词优先）。
 * @param {string} text - 原始预览文本
 * @param {string[]} keywords - 要高亮的关键词
 * @return {string} 带 mark 的 HTML 片段
 */
function highlightKeywords(text, keywords) {
  if (!keywords?.length) return escapeHtml(text);
  let html = escapeHtml(text);
  const sorted = [...keywords].sort((a, b) => b.length - a.length);
  for (const kw of sorted) {
    const safeKw = escapeHtml(kw);
    if (!safeKw) continue;
    const re = new RegExp(safeKw.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "gi");
    html = html.replace(re, `<mark class="kw-hit">${safeKw}</mark>`);
  }
  return html;
}

/**
 * 渲染右侧参考资料列表或通用回答/空状态。
 * @param {SourceItem[]} items
 * @param {string} [mode="course"] course | general
 * @param {SourcesMeta} [meta]
 */
function renderSources(items, mode = "course", meta = {}) {
  sourcesEl.innerHTML = "";
  if (mode === "general") {
    sourcesEl.innerHTML =
      '<div class="empty-sources mode-general">未检索课程资料<br><span>本轮由大模型直接回答</span></div>';
    return;
  }
  if (!items.length) {
    sourcesEl.innerHTML = '<div class="empty-sources">未找到相关参考资料</div>';
    return;
  }

  const queryKeywords = meta.keywords || [];
  const indexHitCount = items.filter(
    (item) => item.match_type === "keyword" || item.match_type === "both"
  ).length;

  if (queryKeywords.length) {
    const banner = document.createElement("div");
    banner.className = "sources-keyword-banner";
    banner.innerHTML = `
      <div class="banner-title">索引词检索</div>
      <div class="banner-chips">
        ${queryKeywords
          .map((kw) => `<span class="keyword-chip">${escapeHtml(kw)}</span>`)
          .join("")}
      </div>
      <div class="banner-note">${
        indexHitCount
          ? `${indexHitCount} 条资料命中索引词`
          : "本轮未命中索引词，以下为语义检索"
      }</div>
    `;
    sourcesEl.appendChild(banner);
  }

  items.forEach((item) => {
    const card = document.createElement("div");
    const isIndexHit =
      item.match_type === "keyword" || item.match_type === "both";
    card.className =
      "source-card" + (isIndexHit ? " source-card-index-hit" : "");
    const itemKeywords = item.matched_keywords || [];
    const previewKeywords =
      itemKeywords.length > 0 ? itemKeywords : queryKeywords;
    const hitBadge =
      isIndexHit && itemKeywords.length
        ? `<span class="source-hit-badge">命中索引 · ${itemKeywords
            .map((kw) => escapeHtml(kw))
            .join(" · ")}</span>`
        : "";
    card.innerHTML = `
      <div class="source-top">
        <span class="source-index">#${item.index}</span>
        <span class="source-dist">相关度 ${item.distance}</span>
      </div>
      ${hitBadge}
      <div class="source-path">${escapeHtml(item.source_path)}</div>
      <span class="source-tag">${item.entry_type === "content" ? "内容" : "文件索引"}</span>
      <span class="source-tag match-${item.match_type || "vector"}">${escapeHtml(item.match_label || "仅语义")}</span>
      <div class="source-preview">${highlightKeywords(item.preview, previewKeywords)}</div>
    `;
    sourcesEl.appendChild(card);
  });
}

/**
 * 转义 HTML 特殊字符以防 XSS。
 * @param {string} str - 原始字符串
 * @return {string} 转义后的字符串
 */
function escapeHtml(str) {
  return str
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

/**
 * 渲染欢迎页与示例问题按钮。
 */
function renderWelcome() {
  chatEl.innerHTML = `
    <div class="welcome" id="welcome">
      <h2>课程知识库助手</h2>
      <p>基于本地 Ollama + Chroma，检索课程资料并流式回答。<br>支持 Markdown、表格、代码高亮。</p>
      <div class="suggestions" id="suggestions"></div>
    </div>
  `;
  const box = document.getElementById("suggestions");
  suggestions.forEach((text) => {
    const btn = document.createElement("button");
    btn.className = "suggestion";
    btn.textContent = text;
    btn.addEventListener("click", () => {
      inputEl.value = text;
      autoResize();
      sendMessage();
    });
    box.appendChild(btn);
  });
}

/**
 * 根据消息数组重建聊天区；空则显示欢迎页。
 * @param {ChatMessage[]} messages
 */
function renderChatFromMessages(messages) {
  chatEl.innerHTML = "";
  if (!messages.length) {
    renderWelcome();
    return;
  }
  messages.forEach((msg) => {
    createMessage(msg.role, msg.content, false, {
      createdAt: msg.createdAt,
    });
  });
}

/**
 * 将完整消息列表裁剪为 API 所需的 role/content 格式。
 * @param {ChatMessage[]} messages
 * @return {ApiHistoryMessage[]}
 */
function getHistoryForApi(messages) {
  return messages.map((m) => ({ role: m.role, content: m.content }));
}

/**
 * 设置流式/busy 状态并禁用或启用输入与发送。
 * @param {boolean} busy - 是否忙碌
 */
function setBusy(busy) {
  isStreaming = busy;
  sendBtn.disabled = busy;
  inputEl.disabled = busy;
}

/**
 * 发送当前输入问题，通过 SSE 流式接收回复并更新 UI。
 */
async function sendMessage() {
  const question = inputEl.value.trim();
  if (!question || isStreaming) return;

  const session = await ensureSession();
  const messages = [...(session.messages || [])];

  inputEl.value = "";
  autoResize();
  setBusy(true);
  setStatus("");
  autoScrollEnabled = true;
  updateScrollBottomBtn();

  const askedAt = Date.now();
  createMessage("user", question, false, { createdAt: askedAt });
  const assistant = createMessage("assistant", "", true);

  let answer = "";
  let latestSources = session.lastSources || [];
  let modeLabel = "课程助手";

  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        question,
        history: getHistoryForApi(messages),
        session_id: session.id,
      }),
    });

    if (!res.ok) {
      throw new Error(`请求失败 (${res.status})`);
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const chunks = buffer.split("\n\n");
      buffer = chunks.pop() || "";

      for (const chunk of chunks) {
        const lines = chunk.split("\n");
        let event = "message";
        let data = "";

        for (const line of lines) {
          if (line.startsWith("event: ")) event = line.slice(7);
          if (line.startsWith("data: ")) data = line.slice(6);
        }
        if (!data) continue;

        const payload = JSON.parse(data);
        if (event === "status") {
          const label = payload.message || "";
          if (payload.phase === "retrieve") {
            assistant.timingEl.classList.remove("hidden");
            startPhaseTimer("正在检索知识库…", assistant.timingEl);
          } else if (payload.phase === "skip") {
            assistant.timingEl.classList.remove("hidden");
            startPhaseTimer("跳过检索…", assistant.timingEl);
          } else if (payload.phase === "llm") {
            assistant.timingEl.classList.remove("hidden");
            startPhaseTimer("正在调用大模型…", assistant.timingEl);
          } else {
            setStatus(label);
          }
        } else if (event === "phase") {
          if (payload.phase === "retrieve" && payload.ms != null) {
            assistant.timingEl.textContent = `检索完成 ${formatSec(payload.ms)}`;
          }
        } else if (event === "mode") {
          if (payload.label) {
            modeLabel = payload.label;
            assistant.meta.textContent = payload.label;
          } else if (payload.mode === "general") {
            modeLabel = "通用回答（未检索）";
            assistant.meta.textContent = modeLabel;
          } else {
            modeLabel = "课程 RAG";
            assistant.meta.textContent = modeLabel;
          }
          if (payload.mode === "general") {
            assistant.body.classList.add("general-answer");
          } else {
            assistant.body.classList.remove("general-answer");
          }
        } else if (event === "sources") {
          latestSources = payload.items || [];
          renderSources(latestSources, payload.mode || "course", {
            keywords: payload.keywords || [],
          });
        } else if (event === "token") {
          answer += payload.content;
          updateAssistantMessage(assistant, answer, false);
        } else if (event === "error") {
          throw new Error(payload.message);
        } else if (event === "done") {
          stopPhaseTimer();
          updateAssistantMessage(assistant, answer, true);
          const finalLabel = payload.label || modeLabel;
          assistant.meta.textContent = formatTimingSummary(
            finalLabel,
            payload.timing
          );
          assistant.timingEl.classList.add("hidden");
          applySessionFromServer(payload.session);
          if (payload.trace?.turn_id) {
            setStatus(
              `已记录追踪 · Turn ${payload.trace.turn_id} · #${payload.trace.trace_id ?? ""}`
            );
          } else {
            setStatus("");
          }
        }
      }
    }
  } catch (err) {
    stopPhaseTimer();
    assistant.body.classList.remove("streaming");
    assistant.contentEl.innerHTML = `<p style="color:var(--danger)">出错了：${escapeHtml(err.message)}</p>`;
    assistant.timingEl.classList.add("hidden");
    setStatus("");
  } finally {
    stopPhaseTimer();
    setBusy(false);
    updateScrollBottomBtn();
    inputEl.focus();
  }
}

/**
 * 加载指定会话的消息、来源并切换为当前会话。
 * @param {string} id - 会话 ID
 */
async function loadSession(id) {
  if (isStreaming) return;
  const res = await fetch(`/api/sessions/${encodeURIComponent(id)}`);
  if (!res.ok) return;
  const session = await res.json();
  applySessionFromServer(session);
  currentSessionId = id;
  renderHistoryList();
  renderChatFromMessages(session.messages || []);
  const sources = session.lastSources || [];
  renderSources(sources, "course", {
    keywords: deriveKeywordsFromSources(sources),
  });
  setStatus("");
  inputEl.value = "";
  autoResize();
  inputEl.focus();
}

/**
 * 清空当前会话选中状态并展示欢迎页与空来源。
 */
function newChat() {
  if (isStreaming) return;
  currentSessionId = null;
  renderWelcome();
  renderSources([]);
  renderHistoryList();
  setStatus("");
  inputEl.value = "";
  autoResize();
  inputEl.focus();
}

sendBtn.addEventListener("click", sendMessage);
newChatBtn.addEventListener("click", newChat);

toggleSourcesBtn.addEventListener("click", () => {
  toggleSourcesPanel(!appEl.classList.contains("sources-collapsed"));
});

closeSourcesBtn.addEventListener("click", () => {
  toggleSourcesPanel(true);
});

collapseHistoryBtn.addEventListener("click", () => {
  toggleHistoryPanel(true);
});

expandHistoryBtn.addEventListener("click", () => {
  toggleHistoryPanel(false);
});

inputEl.addEventListener("input", autoResize);
inputEl.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    sendMessage();
  }
});

scrollBottomBtn?.addEventListener("click", () => {
  scrollToBottom(true);
});

/**
 * 初始化滚动守卫、UI 状态、配置与会话列表，进入首个会话或欢迎页。
 */
async function init() {
  bindChatScrollGuards();
  applyUiState();
  await loadConfig();
  sessions = await fetchSessionList();

  if (sessions.length) {
    await loadSession(sessions[0].id);
  } else {
    renderWelcome();
    renderSources([]);
    renderHistoryList();
  }

  inputEl.focus();
}

init();
