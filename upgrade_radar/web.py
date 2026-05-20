from __future__ import annotations

from dataclasses import asdict
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from .analyzer import analyze
from .config_resolver import (
    load_toml_observations_from_text,
    profile_from_payload,
)
from .knowledge import KnowledgeBase, load_knowledge
from .report import render_markdown


def run_server(host: str = "127.0.0.1", port: int = 8765) -> None:
    server = ThreadingHTTPServer((host, port), UpgradeRadarHandler)
    print(f"TiDB Upgrade Radar Web UI: http://{host}:{port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


class UpgradeRadarHandler(BaseHTTPRequestHandler):
    server_version = "UpgradeRadarHTTP/0.1"

    def do_GET(self) -> None:
        if self.path in {"/", "/index.html"}:
            self._send_html(APP_HTML)
            return
        if self.path == "/api/sample":
            self._send_json(sample_payload())
            return
        self.send_error(404)

    def do_POST(self) -> None:
        if self.path != "/api/analyze":
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            result = analyze_payload(payload)
            self._send_json(result)
        except Exception as exc:  # pragma: no cover - returned to browser
            self._send_json({"error": str(exc)}, status=400)

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_html(self, html: str) -> None:
        body = html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, payload: Any, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def analyze_payload(payload: dict[str, Any]) -> dict[str, Any]:
    current = str(payload.get("current_version") or "").strip()
    target = str(payload.get("target_version") or "").strip()
    if not current or not target:
        raise ValueError("current_version and target_version are required")

    profile_payload = payload.get("profile") or {}
    if isinstance(profile_payload, str):
        profile_payload = json.loads(profile_payload) if profile_payload.strip() else {}
    profile = profile_from_payload(profile_payload)

    for item in payload.get("configs", []):
        component = str(item.get("component") or "tidb").strip().lower()
        content = str(item.get("content") or "")
        if content.strip():
            profile.observations.extend(load_toml_observations_from_text(component, content))

    knowledge_payload = payload.get("knowledge")
    if knowledge_payload:
        if isinstance(knowledge_payload, str):
            knowledge_payload = json.loads(knowledge_payload)
        knowledge = KnowledgeBase(
            config_parameters=knowledge_payload.get("config_parameters", []),
            issues=knowledge_payload.get("issues", []),
            behavior_changes=knowledge_payload.get("behavior_changes", []),
        )
    else:
        knowledge = load_knowledge()

    report = analyze(current, target, knowledge, profile)
    return {"report": report.to_dict(), "markdown": render_markdown(report)}


def sample_payload() -> dict[str, Any]:
    return {
        "current_version": "v6.5.1",
        "target_version": "v7.5.2",
        "profile": {
            "features": {"tiflash": True, "cdc": False, "br": True},
            "global_variables": {"tidb_cost_model_version": "1"},
            "persisted_variables": ["tidb_cost_model_version"],
            "top_sql": [
                {
                    "digest": "demo-digest-1",
                    "sql": "select /*+ INL_JOIN(t1, t2) */ * from t1 join t2 on t1.id = t2.id where t1.status = 'paid'",
                }
            ],
        },
        "configs": [
            {
                "component": "tidb",
                "content": "[performance]\ntxn-entry-size-limit = 6291456\n\n[deprecated]\ndemo-removed-param = true\n",
            }
        ],
    }


APP_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>TiDB Upgrade Radar</title>
  <style>
    :root {
      --bg: #f5f7fa;
      --surface: #ffffff;
      --surface-2: #eef3f7;
      --line: #d7dee8;
      --text: #16212f;
      --muted: #607084;
      --teal: #0f766e;
      --blue: #2563eb;
      --amber: #b45309;
      --red: #b91c1c;
      --green: #15803d;
      --shadow: 0 8px 22px rgba(19, 35, 54, 0.08);
      color-scheme: light;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      min-height: 100vh;
      background: var(--bg);
      color: var(--text);
      font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      letter-spacing: 0;
    }
    button, input, textarea, select {
      font: inherit;
      letter-spacing: 0;
    }
    .app {
      min-height: 100vh;
      display: grid;
      grid-template-rows: auto 1fr;
    }
    header {
      height: 58px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding: 0 20px;
      background: var(--surface);
      border-bottom: 1px solid var(--line);
    }
    .brand {
      display: flex;
      align-items: center;
      gap: 10px;
      min-width: 0;
    }
    .mark {
      width: 30px;
      height: 30px;
      border-radius: 6px;
      display: grid;
      place-items: center;
      color: #fff;
      background: var(--teal);
      font-weight: 800;
      font-size: 14px;
    }
    h1 {
      margin: 0;
      font-size: 17px;
      line-height: 1.2;
    }
    .status {
      display: inline-flex;
      align-items: center;
      gap: 8px;
      color: var(--muted);
      font-size: 13px;
      white-space: nowrap;
    }
    .dot {
      width: 8px;
      height: 8px;
      border-radius: 50%;
      background: var(--green);
    }
    main {
      display: grid;
      grid-template-columns: minmax(360px, 430px) 1fr;
      gap: 16px;
      padding: 16px;
      min-height: 0;
    }
    .panel {
      background: var(--surface);
      border: 1px solid var(--line);
      border-radius: 8px;
      box-shadow: var(--shadow);
      min-width: 0;
    }
    .input-panel {
      display: flex;
      flex-direction: column;
      min-height: 0;
      overflow: hidden;
    }
    .panel-head {
      padding: 14px 16px;
      border-bottom: 1px solid var(--line);
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
    }
    .panel-title {
      font-weight: 750;
      font-size: 14px;
    }
    .form {
      overflow: auto;
      padding: 14px 16px 16px;
    }
    .grid-2 {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 10px;
    }
    label {
      display: grid;
      gap: 6px;
      color: var(--muted);
      font-size: 12px;
      font-weight: 650;
    }
    input[type="text"], textarea {
      width: 100%;
      color: var(--text);
      background: #fff;
      border: 1px solid var(--line);
      border-radius: 6px;
      padding: 9px 10px;
      outline: none;
    }
    input[type="text"]:focus, textarea:focus {
      border-color: var(--blue);
      box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12);
    }
    textarea {
      min-height: 150px;
      resize: vertical;
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 12px;
      line-height: 1.45;
    }
    .toggle-row {
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 8px;
      margin: 12px 0;
    }
    .toggle {
      display: flex;
      align-items: center;
      justify-content: center;
      gap: 8px;
      height: 36px;
      border: 1px solid var(--line);
      border-radius: 6px;
      background: var(--surface-2);
      color: var(--text);
      cursor: pointer;
      font-size: 13px;
      font-weight: 650;
    }
    .toggle input {
      accent-color: var(--teal);
    }
    .actions {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 10px;
      margin-top: 12px;
    }
    button {
      height: 38px;
      border-radius: 6px;
      border: 1px solid var(--line);
      background: #fff;
      color: var(--text);
      cursor: pointer;
      font-weight: 720;
    }
    button.primary {
      border-color: var(--teal);
      background: var(--teal);
      color: #fff;
    }
    button:disabled {
      opacity: 0.6;
      cursor: wait;
    }
    .workspace {
      display: grid;
      grid-template-rows: auto auto 1fr;
      gap: 12px;
      min-width: 0;
      min-height: 0;
    }
    .summary {
      display: grid;
      grid-template-columns: repeat(5, minmax(96px, 1fr));
      gap: 10px;
    }
    .metric {
      background: var(--surface);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 12px;
      min-width: 0;
    }
    .metric strong {
      display: block;
      font-size: 24px;
      line-height: 1.1;
      margin-bottom: 4px;
    }
    .metric span {
      color: var(--muted);
      font-size: 12px;
      font-weight: 650;
    }
    .metric.critical strong { color: var(--red); }
    .metric.high strong { color: #c2410c; }
    .metric.medium strong { color: var(--amber); }
    .metric.low strong { color: var(--teal); }
    .tabs {
      display: flex;
      gap: 6px;
      padding: 8px;
      background: var(--surface);
      border: 1px solid var(--line);
      border-radius: 8px;
      overflow-x: auto;
    }
    .tab {
      height: 32px;
      padding: 0 12px;
      border-radius: 6px;
      border: 1px solid transparent;
      background: transparent;
      white-space: nowrap;
      font-size: 13px;
    }
    .tab.active {
      color: #fff;
      background: var(--blue);
      border-color: var(--blue);
    }
    .results {
      overflow: auto;
      padding: 14px;
    }
    .finding {
      padding: 13px 0 15px;
      border-bottom: 1px solid var(--line);
    }
    .finding:first-child { padding-top: 0; }
    .finding:last-child { border-bottom: 0; }
    .finding-head {
      display: flex;
      align-items: flex-start;
      justify-content: space-between;
      gap: 12px;
      margin-bottom: 9px;
    }
    .finding-title {
      font-weight: 780;
      line-height: 1.3;
      overflow-wrap: anywhere;
    }
    .badge {
      flex: 0 0 auto;
      min-width: 52px;
      text-align: center;
      border-radius: 999px;
      padding: 4px 8px;
      font-size: 12px;
      font-weight: 780;
      color: #fff;
    }
    .badge.critical { background: var(--red); }
    .badge.high { background: #c2410c; }
    .badge.medium { background: var(--amber); }
    .badge.low { background: var(--teal); }
    .badge.info { background: var(--muted); }
    dl {
      display: grid;
      grid-template-columns: minmax(120px, 180px) 1fr;
      gap: 6px 12px;
      margin: 0;
      font-size: 13px;
    }
    dt {
      color: var(--muted);
      font-weight: 680;
    }
    dd {
      margin: 0;
      min-width: 0;
      overflow-wrap: anywhere;
    }
    code {
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 12px;
      background: var(--surface-2);
      padding: 2px 5px;
      border-radius: 4px;
    }
    pre {
      margin: 0;
      white-space: pre-wrap;
      word-break: break-word;
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 12px;
      line-height: 1.5;
    }
    .empty {
      color: var(--muted);
      padding: 32px;
      text-align: center;
    }
    .error {
      color: var(--red);
      background: #fff1f2;
      border: 1px solid #fecdd3;
      padding: 10px 12px;
      border-radius: 6px;
      margin-bottom: 10px;
      display: none;
      font-size: 13px;
    }
    @media (max-width: 980px) {
      main {
        grid-template-columns: 1fr;
      }
      .summary {
        grid-template-columns: repeat(2, 1fr);
      }
      header {
        padding: 0 14px;
      }
    }
  </style>
</head>
<body>
  <div class="app">
    <header>
      <div class="brand">
        <div class="mark">UR</div>
        <h1>TiDB Upgrade Radar</h1>
      </div>
      <div class="status"><span class="dot"></span><span id="statusText">本地分析引擎</span></div>
    </header>

    <main>
      <section class="panel input-panel">
        <div class="panel-head">
          <div class="panel-title">分析输入</div>
          <button id="sampleBtn" type="button">载入示例</button>
        </div>
        <div class="form">
          <div class="grid-2">
            <label>当前版本
              <input id="currentVersion" type="text" value="v6.5.1" />
            </label>
            <label>目标版本
              <input id="targetVersion" type="text" value="v7.5.2" />
            </label>
          </div>

          <div class="toggle-row">
            <label class="toggle"><input id="featureTiflash" type="checkbox" checked />TiFlash</label>
            <label class="toggle"><input id="featureCdc" type="checkbox" />CDC</label>
            <label class="toggle"><input id="featureBr" type="checkbox" checked />BR</label>
          </div>

          <label>集群画像 JSON
            <textarea id="profileJson"></textarea>
          </label>

          <label style="margin-top: 12px;">TiDB 配置 TOML
            <textarea id="tidbToml"></textarea>
          </label>

          <div class="actions">
            <button id="analyzeBtn" type="button" class="primary">生成报告</button>
            <button id="copyMarkdownBtn" type="button">复制 Markdown</button>
          </div>
        </div>
      </section>

      <section class="workspace">
        <div id="summary" class="summary"></div>
        <div class="tabs">
          <button class="tab active" data-tab="top">优先处理</button>
          <button class="tab" data-tab="config">参数</button>
          <button class="tab" data-tab="issues">Bug / Known Issue</button>
          <button class="tab" data-tab="behavior">行为变化</button>
          <button class="tab" data-tab="markdown">Markdown</button>
        </div>
        <div class="panel results">
          <div id="errorBox" class="error"></div>
          <div id="results" class="empty">等待分析结果</div>
        </div>
      </section>
    </main>
  </div>

  <script>
    const state = { report: null, markdown: "", tab: "top" };
    const riskText = { critical: "严重", high: "高", medium: "中", low: "低", info: "信息" };

    const $ = (id) => document.getElementById(id);

    async function loadSample() {
      const response = await fetch("/api/sample");
      const sample = await response.json();
      $("currentVersion").value = sample.current_version;
      $("targetVersion").value = sample.target_version;
      $("featureTiflash").checked = Boolean(sample.profile.features.tiflash);
      $("featureCdc").checked = Boolean(sample.profile.features.cdc);
      $("featureBr").checked = Boolean(sample.profile.features.br);
      $("profileJson").value = JSON.stringify({
        global_variables: sample.profile.global_variables,
        persisted_variables: sample.profile.persisted_variables,
        top_sql: sample.profile.top_sql
      }, null, 2);
      $("tidbToml").value = sample.configs[0].content;
    }

    function buildPayload() {
      let profile = {};
      const rawProfile = $("profileJson").value.trim();
      if (rawProfile) profile = JSON.parse(rawProfile);
      profile.features = {
        ...(profile.features || {}),
        tiflash: $("featureTiflash").checked,
        cdc: $("featureCdc").checked,
        br: $("featureBr").checked
      };
      return {
        current_version: $("currentVersion").value.trim(),
        target_version: $("targetVersion").value.trim(),
        profile,
        configs: [{ component: "tidb", content: $("tidbToml").value }]
      };
    }

    async function analyze() {
      const btn = $("analyzeBtn");
      const errorBox = $("errorBox");
      btn.disabled = true;
      errorBox.style.display = "none";
      $("statusText").textContent = "分析中";
      try {
        const response = await fetch("/api/analyze", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(buildPayload())
        });
        const payload = await response.json();
        if (!response.ok || payload.error) throw new Error(payload.error || "分析失败");
        state.report = payload.report;
        state.markdown = payload.markdown;
        renderSummary();
        renderResults();
        $("statusText").textContent = "分析完成";
      } catch (error) {
        errorBox.textContent = error.message;
        errorBox.style.display = "block";
        $("statusText").textContent = "需要修正输入";
      } finally {
        btn.disabled = false;
      }
    }

    function renderSummary() {
      const counts = state.report?.summary?.risk_counts || {};
      const total = state.report?.summary?.total_findings || 0;
      $("summary").innerHTML = [
        metric("全部", total, ""),
        metric("严重", counts.critical || 0, "critical"),
        metric("高风险", counts.high || 0, "high"),
        metric("中风险", counts.medium || 0, "medium"),
        metric("低风险", counts.low || 0, "low")
      ].join("");
    }

    function metric(label, value, cls) {
      return `<div class="metric ${cls}"><strong>${escapeHtml(String(value))}</strong><span>${escapeHtml(label)}</span></div>`;
    }

    function renderResults() {
      const report = state.report;
      if (!report) return;
      let items = [];
      if (state.tab === "top") items = report.summary.top_risks || [];
      if (state.tab === "config") items = report.config_findings || [];
      if (state.tab === "issues") items = report.issue_findings || [];
      if (state.tab === "behavior") items = report.behavior_findings || [];
      if (state.tab === "markdown") {
        $("results").className = "";
        $("results").innerHTML = `<pre>${escapeHtml(state.markdown)}</pre>`;
        return;
      }
      $("results").className = items.length ? "" : "empty";
      $("results").innerHTML = items.length ? items.map(renderFinding).join("") : "没有匹配项";
    }

    function renderFinding(item) {
      const risk = item.risk_level || "info";
      const title = item.title || item.name || item.id || "未命名项";
      const rows = [];
      if (item.kind === "config_parameter") {
        rows.push(["当前默认值", code(item.current_default)]);
        rows.push(["目标默认值", code(item.target_default)]);
        rows.push(["当前实际值", `${code(item.current_effective_value)} · ${escapeHtml(item.current_value_source || "")}`]);
        rows.push(["显式设置", `${code(item.is_explicitly_set)} · ${escapeHtml(item.explicit_source || "无")}`]);
        rows.push(["升级后预测", `${code(item.target_predicted_value)} · ${escapeHtml(item.prediction_confidence || "")}`]);
        rows.push(["判断", item.reason || ""]);
      } else if (item.kind === "issue") {
        rows.push(["分类", item.category_label || ""]);
        rows.push(["影响版本", code(item.affected_versions)]);
        rows.push(["修复版本", code(item.fixed_versions)]);
        rows.push(["相关性", `${code(item.relevance?.level)} · ${escapeHtml((item.relevance?.reasons || []).join("；"))}`]);
        rows.push(["触发条件", (item.trigger_conditions || []).join("；")]);
      } else {
        rows.push(["组件", code(item.component)]);
        rows.push(["引入版本", code(item.introduced_version)]);
        rows.push(["影响范围", (item.impact_areas || []).join("，")]);
        rows.push(["相关性", `${code(item.relevance?.level)} · ${escapeHtml((item.relevance?.reasons || []).join("；"))}`]);
        rows.push(["描述", item.description || ""]);
      }
      rows.push(["建议", item.recommendation || item.workaround || ""]);
      return `
        <article class="finding">
          <div class="finding-head">
            <div class="finding-title">${escapeHtml(title)}</div>
            <span class="badge ${risk}">${escapeHtml(riskText[risk] || risk)}</span>
          </div>
          <dl>${rows.map(([k, v]) => `<dt>${escapeHtml(k)}</dt><dd>${v || ""}</dd>`).join("")}</dl>
        </article>
      `;
    }

    function code(value) {
      if (value === null || value === undefined) return "<code>无</code>";
      return `<code>${escapeHtml(String(value))}</code>`;
    }

    function escapeHtml(value) {
      return value
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;")
        .replaceAll("'", "&#39;");
    }

    document.querySelectorAll(".tab").forEach((button) => {
      button.addEventListener("click", () => {
        document.querySelectorAll(".tab").forEach((item) => item.classList.remove("active"));
        button.classList.add("active");
        state.tab = button.dataset.tab;
        renderResults();
      });
    });

    $("sampleBtn").addEventListener("click", loadSample);
    $("analyzeBtn").addEventListener("click", analyze);
    $("copyMarkdownBtn").addEventListener("click", async () => {
      if (!state.markdown) return;
      await navigator.clipboard.writeText(state.markdown);
      $("statusText").textContent = "Markdown 已复制";
    });

    loadSample().then(analyze);
  </script>
</body>
</html>
"""

