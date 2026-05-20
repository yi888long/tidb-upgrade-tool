from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any
import re

from .config_resolver import ClusterProfile
from .knowledge import KnowledgeBase
from .versioning import Version, crossed, satisfies, satisfies_any


RISK_RANK = {"info": 0, "low": 1, "medium": 2, "high": 3, "critical": 4}
RISK_LABELS = {value: key for key, value in RISK_RANK.items()}


@dataclass
class AnalysisReport:
    current_version: str
    target_version: str
    summary: dict[str, Any] = field(default_factory=dict)
    config_findings: list[dict[str, Any]] = field(default_factory=list)
    issue_findings: list[dict[str, Any]] = field(default_factory=list)
    behavior_findings: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def analyze(
    current_version: str,
    target_version: str,
    knowledge: KnowledgeBase,
    profile: ClusterProfile | None = None,
) -> AnalysisReport:
    profile = profile or ClusterProfile()
    report = AnalysisReport(current_version=current_version, target_version=target_version)
    report.config_findings = [
        finding
        for parameter in knowledge.config_parameters
        if (finding := analyze_config_parameter(parameter, current_version, target_version, profile)) is not None
    ]
    report.issue_findings = [
        finding
        for issue in knowledge.issues
        if (finding := analyze_issue(issue, current_version, target_version, profile)) is not None
    ]
    report.behavior_findings = [
        finding
        for change in knowledge.behavior_changes
        if (finding := analyze_behavior_change(change, current_version, target_version, profile)) is not None
    ]
    report.summary = summarize(report)
    return report


def analyze_config_parameter(
    parameter: dict[str, Any],
    current_version: str,
    target_version: str,
    profile: ClusterProfile,
) -> dict[str, Any] | None:
    current_default = _default_at_version(parameter, current_version)
    target_default = _default_at_version(parameter, target_version)
    current_supported = _is_supported(parameter, current_version)
    target_supported = _is_supported(parameter, target_version)
    if not current_supported:
        current_default = None
    if not target_supported:
        target_default = None

    resolved = profile.resolve_parameter(parameter)
    current_effective = resolved.current_value if resolved.current_value is not None else current_default
    current_source = resolved.current_source if resolved.current_value is not None else "default"
    default_changed = not _value_equal(current_default, target_default)

    prediction_confidence = "high"
    prediction_notes: list[str] = []

    if not target_supported:
        target_predicted = None
        behavior_changed = current_effective is not None
        risk_level = "high" if current_effective is not None else "medium"
        reason = "目标版本不再支持该参数或该参数已被移除。"
    elif resolved.is_explicit:
        target_predicted = resolved.explicit_value
        behavior_changed = not _value_equal(current_effective, target_predicted)
        risk_level = _downgrade(parameter.get("risk_level", "medium")) if default_changed else "low"
        reason = "当前集群显式设置了该参数，目标版本默认值变化预计不会直接改变实际值。"
        if not default_changed:
            reason = "当前集群显式设置了该参数，升级后预计继续沿用该值。"
    else:
        target_predicted = target_default
        behavior_changed = not _value_equal(current_effective, target_predicted)
        risk_level = parameter.get("risk_level", "medium") if behavior_changed or default_changed else "info"
        reason = "当前未发现显式设置，升级后预计继承目标版本默认值。"
        if current_source == "runtime_variable" and current_default is not None and not _value_equal(current_effective, current_default):
            prediction_confidence = "low"
            risk_level = _max_risk(risk_level, "medium")
            prediction_notes.append("运行时观测值不同于当前默认值，但未声明为持久化或显式设置。")
            reason = "存在运行时观测值，但其是否会在升级后保留不明确。"

    if not current_supported and not target_supported and current_effective is None:
        return None

    if risk_level == "info" and not behavior_changed and not default_changed:
        return None

    if resolved.is_explicit and default_changed and _value_equal(current_effective, target_predicted):
        prediction_notes.append("默认值变化被当前显式配置覆盖；仍建议确认是否继续保持旧行为。")

    return {
        "kind": "config_parameter",
        "name": parameter["name"],
        "component": parameter.get("component", "tidb"),
        "scope": parameter.get("scope", "unknown"),
        "current_default": current_default,
        "target_default": target_default,
        "current_effective_value": current_effective,
        "current_value_source": current_source,
        "is_explicitly_set": resolved.is_explicit,
        "explicit_source": resolved.explicit_source,
        "target_predicted_value": target_predicted,
        "prediction_confidence": prediction_confidence,
        "prediction_notes": prediction_notes,
        "current_supported": current_supported,
        "target_supported": target_supported,
        "default_changed": default_changed,
        "behavior_changed": behavior_changed,
        "risk_level": risk_level,
        "impact_areas": parameter.get("impact_areas", []),
        "reason": reason,
        "recommendation": parameter.get("recommendation", ""),
        "source_urls": parameter.get("source_urls", []),
    }


def analyze_issue(
    issue: dict[str, Any],
    current_version: str,
    target_version: str,
    profile: ClusterProfile,
) -> dict[str, Any] | None:
    affected = issue.get("affected_versions")
    current_affected = satisfies_any(current_version, affected)
    target_affected = satisfies_any(target_version, affected)
    if not current_affected and not target_affected:
        return None

    if current_affected and not target_affected:
        category = "current_bug_fixed_by_target"
        category_label = "当前版本风险，目标版本预计已修复"
    elif target_affected and not current_affected:
        category = "target_known_issue"
        category_label = "目标版本 known issue"
    else:
        category = "still_affected_after_upgrade"
        category_label = "升级后仍需关注"

    relevance = _relevance(issue, profile)
    base_risk = _risk_from_severity(issue.get("severity", "medium"))
    risk_level = base_risk if relevance["level"] != "low" else _downgrade(base_risk)
    if category == "target_known_issue":
        risk_level = _max_risk(risk_level, "medium")

    return {
        "kind": "issue",
        "id": issue.get("id"),
        "title": issue.get("title"),
        "category": category,
        "category_label": category_label,
        "issue_type": issue.get("issue_type", "bug"),
        "severity": issue.get("severity", "medium"),
        "risk_level": risk_level,
        "components": issue.get("components", []),
        "affected_versions": affected,
        "fixed_versions": issue.get("fixed_versions"),
        "risk_tags": issue.get("risk_tags", []),
        "trigger_conditions": issue.get("trigger_conditions", []),
        "relevance": relevance,
        "workaround": issue.get("workaround", ""),
        "recommendation": issue.get("recommendation", ""),
        "source_urls": issue.get("source_urls", []),
    }


def analyze_behavior_change(
    change: dict[str, Any],
    current_version: str,
    target_version: str,
    profile: ClusterProfile,
) -> dict[str, Any] | None:
    introduced = change.get("introduced_version")
    if not introduced or not crossed(current_version, target_version, introduced):
        return None
    relevance = _relevance(change, profile)
    risk_level = change.get("risk_level", "medium")
    if relevance["level"] == "low":
        risk_level = _downgrade(risk_level)
    return {
        "kind": "behavior_change",
        "id": change.get("id"),
        "title": change.get("title"),
        "component": change.get("component", "tidb"),
        "introduced_version": introduced,
        "risk_level": risk_level,
        "impact_areas": change.get("impact_areas", []),
        "description": change.get("description", ""),
        "relevance": relevance,
        "recommendation": change.get("recommendation", ""),
        "source_urls": change.get("source_urls", []),
    }


def summarize(report: AnalysisReport) -> dict[str, Any]:
    all_findings = [*report.config_findings, *report.issue_findings, *report.behavior_findings]
    risk_counts = {name: 0 for name in ["critical", "high", "medium", "low", "info"]}
    for item in all_findings:
        risk_counts[item.get("risk_level", "info")] += 1
    return {
        "total_findings": len(all_findings),
        "risk_counts": risk_counts,
        "config_findings": len(report.config_findings),
        "issue_findings": len(report.issue_findings),
        "behavior_findings": len(report.behavior_findings),
        "top_risks": [
            item
            for item in sorted(all_findings, key=lambda item: RISK_RANK.get(item.get("risk_level", "info"), 0), reverse=True)
            if RISK_RANK.get(item.get("risk_level", "info"), 0) >= RISK_RANK["high"]
        ][:10],
    }


def _default_at_version(parameter: dict[str, Any], version: str) -> Any | None:
    defaults = parameter.get("defaults", [])
    if not defaults:
        return None
    parsed = Version.parse(version)
    selected: Any | None = None
    selected_version: Version | None = None
    for item in defaults:
        item_version = Version.parse(item["version"])
        if item_version <= parsed and (selected_version is None or item_version > selected_version):
            selected = item.get("value")
            selected_version = item_version
    return selected


def _is_supported(parameter: dict[str, Any], version: str) -> bool:
    introduced = parameter.get("introduced_version")
    removed = parameter.get("removed_version")
    parsed = Version.parse(version)
    if introduced and parsed < Version.parse(introduced):
        return False
    if removed and parsed >= Version.parse(removed):
        return False
    if parameter.get("supported_versions"):
        return satisfies(version, parameter["supported_versions"])
    return True


def _value_equal(left: Any, right: Any) -> bool:
    return _normalize_value(left) == _normalize_value(right)


def _normalize_value(value: Any) -> str:
    if value is None:
        return "<none>"
    if isinstance(value, bool):
        return "true" if value else "false"
    text = str(value).strip()
    lowered = text.lower()
    if lowered in {"true", "false"}:
        return lowered
    return text


def _risk_from_severity(severity: str) -> str:
    severity = str(severity).lower()
    if severity in {"critical", "p0", "p1"}:
        return "critical"
    if severity in {"high", "p2"}:
        return "high"
    if severity in {"medium", "p3"}:
        return "medium"
    if severity in {"low", "p4"}:
        return "low"
    return "medium"


def _downgrade(risk: str) -> str:
    rank = max(RISK_RANK.get(risk, 2) - 1, 0)
    return RISK_LABELS[rank]


def _max_risk(left: str, right: str) -> str:
    return left if RISK_RANK.get(left, 0) >= RISK_RANK.get(right, 0) else right


def _relevance(record: dict[str, Any], profile: ClusterProfile) -> dict[str, Any]:
    reasons: list[str] = []
    score = 1

    feature_flags = [str(item).lower() for item in record.get("feature_flags", [])]
    if feature_flags:
        enabled = [flag for flag in feature_flags if profile.features.get(flag)]
        if enabled:
            score += 2
            reasons.append(f"集群画像启用了相关能力：{', '.join(enabled)}")
        else:
            score -= 1
            reasons.append(f"集群画像未显示启用相关能力：{', '.join(feature_flags)}")

    sql_text = "\n".join(str(item.get("sql", "")) for item in profile.top_sql).lower()
    for tag in record.get("risk_tags", []):
        tag_text = str(tag).lower()
        if tag_text in {"index_join", "indexjoin"} and re.search(r"\b(index_join|inl_join|indexjoin)\b", sql_text):
            score += 2
            reasons.append("Top SQL 中出现 IndexJoin / INL_JOIN 相关特征。")
        if tag_text == "tiflash" and profile.features.get("tiflash"):
            score += 2
            reasons.append("集群启用了 TiFlash。")
        if tag_text == "br" and profile.features.get("br"):
            score += 2
            reasons.append("集群启用了 BR 相关流程。")
        if tag_text == "cdc" and profile.features.get("cdc"):
            score += 2
            reasons.append("集群启用了 CDC。")

    if score >= 3:
        level = "high"
    elif score <= 0:
        level = "low"
    else:
        level = "medium"
    if not reasons:
        reasons.append("未提供足够集群画像，按通用相关性处理。")
    return {"level": level, "reasons": reasons}
