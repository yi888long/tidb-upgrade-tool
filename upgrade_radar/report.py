from __future__ import annotations

from typing import Any

from .analyzer import AnalysisReport, RISK_RANK


RISK_TEXT = {
    "critical": "严重",
    "high": "高",
    "medium": "中",
    "low": "低",
    "info": "信息",
}


def render_markdown(report: AnalysisReport) -> str:
    lines: list[str] = []
    summary = report.summary
    counts = summary.get("risk_counts", {})

    lines.extend(
        [
            "# TiDB 升级影响分析报告",
            "",
            f"升级路径：`{report.current_version}` → `{report.target_version}`",
            "",
            "## 结论",
            "",
            (
                f"共发现 {summary.get('total_findings', 0)} 项需要关注的信息："
                f"严重 {counts.get('critical', 0)} 项，"
                f"高风险 {counts.get('high', 0)} 项，"
                f"中风险 {counts.get('medium', 0)} 项，"
                f"低风险 {counts.get('low', 0)} 项。"
            ),
            "",
        ]
    )

    top_risks = summary.get("top_risks", [])
    if top_risks:
        lines.extend(["## 优先处理项", ""])
        for index, item in enumerate(top_risks, start=1):
            lines.extend(_render_compact_finding(index, item))
        lines.append("")

    _render_section(lines, "参数有效值变化", report.config_findings, _render_config_finding)
    _render_section(lines, "Bug / Known Issue", report.issue_findings, _render_issue_finding)
    _render_section(lines, "行为变化", report.behavior_findings, _render_behavior_finding)

    lines.extend(
        [
            "## 建议验证清单",
            "",
            "- 对高风险参数涉及的 Top SQL 做执行计划对比。",
            "- 对当前版本命中的 wrong result、data loss、planner/executor 类问题做专项验证。",
            "- 对目标版本 known issue 中与你的集群画像相关的项目准备规避方案。",
            "- 对报告中预测置信度为 low 的参数补充显式配置来源，例如配置文件、持久化变量或 SHOW CONFIG 结果。",
            "",
        ]
    )
    return "\n".join(lines)


def _render_section(lines: list[str], title: str, findings: list[dict[str, Any]], renderer) -> None:
    if not findings:
        return
    lines.extend([f"## {title}", ""])
    ordered = sorted(findings, key=lambda item: RISK_RANK.get(item.get("risk_level", "info"), 0), reverse=True)
    for index, item in enumerate(ordered, start=1):
        lines.extend(renderer(index, item))
    lines.append("")


def _render_compact_finding(index: int, item: dict[str, Any]) -> list[str]:
    title = item.get("title") or item.get("name") or item.get("id")
    risk = RISK_TEXT.get(item.get("risk_level", "info"), item.get("risk_level", "info"))
    return [f"{index}. **[{risk}] {title}**", f"   - 建议：{item.get('recommendation') or item.get('workaround') or '需要人工确认。'}", ""]


def _render_config_finding(index: int, item: dict[str, Any]) -> list[str]:
    risk = RISK_TEXT.get(item.get("risk_level", "info"), item.get("risk_level", "info"))
    lines = [
        f"### {index}. [{risk}] `{item['name']}`",
        "",
        f"- 组件：`{item.get('component')}` / 范围：`{item.get('scope')}`",
        f"- 当前版本默认值：`{_fmt(item.get('current_default'))}`",
        f"- 目标版本默认值：`{_fmt(item.get('target_default'))}`",
        f"- 当前集群实际值：`{_fmt(item.get('current_effective_value'))}`，来源：`{item.get('current_value_source')}`",
        f"- 是否显式设置：`{item.get('is_explicitly_set')}`，显式来源：`{item.get('explicit_source') or '无'}`",
        f"- 升级后预测值：`{_fmt(item.get('target_predicted_value'))}`，预测置信度：`{item.get('prediction_confidence')}`",
        f"- 影响范围：{', '.join(item.get('impact_areas') or []) or '未标注'}",
        f"- 判断：{item.get('reason')}",
    ]
    if item.get("prediction_notes"):
        lines.append(f"- 备注：{'；'.join(item['prediction_notes'])}")
    if item.get("recommendation"):
        lines.append(f"- 建议：{item['recommendation']}")
    if item.get("source_urls"):
        lines.append(f"- 证据：{', '.join(item['source_urls'])}")
    lines.append("")
    return lines


def _render_issue_finding(index: int, item: dict[str, Any]) -> list[str]:
    risk = RISK_TEXT.get(item.get("risk_level", "info"), item.get("risk_level", "info"))
    relevance = item.get("relevance", {})
    lines = [
        f"### {index}. [{risk}] {item.get('title')}",
        "",
        f"- 分类：{item.get('category_label')}",
        f"- Issue ID：`{item.get('id')}`",
        f"- 严重程度：`{item.get('severity')}`",
        f"- 影响组件：{', '.join(item.get('components') or []) or '未标注'}",
        f"- 影响版本：`{item.get('affected_versions')}`",
        f"- 修复版本：`{item.get('fixed_versions')}`",
        f"- 当前相关性：`{relevance.get('level')}`，原因：{'；'.join(relevance.get('reasons', []))}",
    ]
    if item.get("trigger_conditions"):
        lines.append(f"- 触发条件：{'；'.join(item['trigger_conditions'])}")
    if item.get("workaround"):
        lines.append(f"- 规避方案：{item['workaround']}")
    if item.get("recommendation"):
        lines.append(f"- 建议：{item['recommendation']}")
    if item.get("source_urls"):
        lines.append(f"- 证据：{', '.join(item['source_urls'])}")
    lines.append("")
    return lines


def _render_behavior_finding(index: int, item: dict[str, Any]) -> list[str]:
    risk = RISK_TEXT.get(item.get("risk_level", "info"), item.get("risk_level", "info"))
    relevance = item.get("relevance", {})
    lines = [
        f"### {index}. [{risk}] {item.get('title')}",
        "",
        f"- 组件：`{item.get('component')}`",
        f"- 引入版本：`{item.get('introduced_version')}`",
        f"- 影响范围：{', '.join(item.get('impact_areas') or []) or '未标注'}",
        f"- 描述：{item.get('description')}",
        f"- 当前相关性：`{relevance.get('level')}`，原因：{'；'.join(relevance.get('reasons', []))}",
    ]
    if item.get("recommendation"):
        lines.append(f"- 建议：{item['recommendation']}")
    if item.get("source_urls"):
        lines.append(f"- 证据：{', '.join(item['source_urls'])}")
    lines.append("")
    return lines


def _fmt(value: Any) -> str:
    if value is None:
        return "无"
    return str(value)

